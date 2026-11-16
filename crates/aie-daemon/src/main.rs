use std::env;
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::process;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

const MAX_CLIENTS: usize = 4;
const MAX_QUERY_BYTES: u64 = 64 * 1024;
const MAX_RESPONSE_LINE_BYTES: u64 = 1024 * 1024;
const MODEL_IDLE_TIMEOUT: Duration = Duration::from_secs(90);

struct ClientSlot(Arc<AtomicUsize>);

impl ClientSlot {
    fn acquire(active: &Arc<AtomicUsize>) -> Option<Self> {
        active.fetch_update(Ordering::AcqRel, Ordering::Acquire, |count| {
            if count < MAX_CLIENTS { Some(count + 1) } else { None }
        }).ok().map(|_| Self(Arc::clone(active)))
    }
}

impl Drop for ClientSlot {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::AcqRel);
    }
}

fn read_bounded_line<R: BufRead>(reader: &mut R, line: &mut String, limit: u64) -> std::io::Result<usize> {
    line.clear();
    let size = reader.take(limit + 1).read_line(line)?;
    if size as u64 > limit {
        return Err(std::io::Error::new(std::io::ErrorKind::InvalidData, "Request or response line is too large"));
    }
    Ok(size)
}

fn get_socket_path() -> PathBuf {
    if let Ok(runtime_dir) = env::var("XDG_RUNTIME_DIR") {
        PathBuf::from(runtime_dir).join("aie.sock")
    } else {
        PathBuf::from("/tmp").join(format!("aie_{}.sock", libc_getuid()))
    }
}

fn libc_getuid() -> u32 {
    // Standard unix getuid
    unsafe {
        extern "C" {
            fn getuid() -> u32;
        }
        getuid()
    }
}

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 16);
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c < ' ' => out.push_str(&format!("\\u{:04x}", c as u32)),
            _ => out.push(c),
        }
    }
    out
}

fn query_ollama_stream<W: Write>(query: &str, mut output: W) -> Result<(usize, u128), Box<dyn std::error::Error>> {
    let start = Instant::now();
    let address: SocketAddr = "127.0.0.1:11434".parse()?;
    let mut stream = TcpStream::connect_timeout(&address, Duration::from_secs(3))?;
    stream.set_read_timeout(Some(MODEL_IDLE_TIMEOUT))?;
    stream.set_write_timeout(Some(MODEL_IDLE_TIMEOUT))?;

    let body = format!(
        r#"{{"model":"qwen2.5-coder:3b","prompt":"{}","stream":true,"options":{{"num_ctx":2048}},"keep_alive":"5m"}}"#,
        json_escape(query)
    );

    let req = format!(
        "POST /api/generate HTTP/1.1\r\nHost: 127.0.0.1:11434\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
        body.len(),
        body
    );

    stream.write_all(req.as_bytes())?;

    let mut reader = BufReader::new(stream);
    let mut line = String::new();

    // Skip headers
    loop {
        if read_bounded_line(&mut reader, &mut line, MAX_RESPONSE_LINE_BYTES)? == 0 {
            break;
        }
        if line == "\r\n" || line == "\n" {
            break;
        }
    }

    let mut token_count = 0;

    // Read json chunk per line
    loop {
        if read_bounded_line(&mut reader, &mut line, MAX_RESPONSE_LINE_BYTES)? == 0 {
            break;
        }

        if let Some(pos) = line.find("\"response\":\"") {
            let rest = &line[pos + 12..];
            let mut token = String::new();
            let mut chars = rest.chars();
            let mut escape = false;

            while let Some(c) = chars.next() {
                if escape {
                    match c {
                        'n' => token.push('\n'),
                        't' => token.push('\t'),
                        'r' => token.push('\r'),
                        '\"' => token.push('\"'),
                        '\\' => token.push('\\'),
                        other => token.push(other),
                    }
                    escape = false;
                } else if c == '\\' {
                    escape = true;
                } else if c == '"' {
                    break;
                } else {
                    token.push(c);
                }
            }

            output.write_all(token.as_bytes())?;
            output.flush()?;
            token_count += 1;
        }
    }

    let elapsed = start.elapsed().as_millis();
    Ok((token_count, elapsed))
}

fn handle_client(stream: &mut UnixStream) -> Result<(), Box<dyn std::error::Error>> {
    stream.set_read_timeout(Some(Duration::from_secs(5)))?;
    stream.set_write_timeout(Some(MODEL_IDLE_TIMEOUT))?;
    let mut reader = BufReader::new(stream.try_clone()?);
    let mut query = String::new();
    if read_bounded_line(&mut reader, &mut query, MAX_QUERY_BYTES)? > 0 {
        let query = query.trim();
        if !query.is_empty() {
            query_ollama_stream(query, stream)?;
        }
    }
    Ok(())
}

fn run_daemon() -> Result<(), Box<dyn std::error::Error>> {
    let sock_path = get_socket_path();
    if sock_path.exists() {
        if UnixStream::connect(&sock_path).is_ok() {
            return Err("An AIE daemon is already running".into());
        }
        fs::remove_file(&sock_path)?;
    }

    let listener = UnixListener::bind(&sock_path)?;
    println!("[aie-daemon] Listening on {}", sock_path.display());
    let active = Arc::new(AtomicUsize::new(0));

    for stream in listener.incoming() {
        match stream {
            Ok(mut stream) => {
                let Some(slot) = ClientSlot::acquire(&active) else {
                    let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
                    let _ = stream.write_all(b"AIE is busy. Try again after another request finishes.\n");
                    continue;
                };
                thread::spawn(move || {
                    let _slot = slot;
                    if let Err(error) = handle_client(&mut stream) {
                        eprintln!("[aie-daemon] Client failed: {}", error);
                        let _ = stream.write_all(format!("AIE request failed: {}\n", error).as_bytes());
                    }
                });
            }
            Err(err) => {
                eprintln!("[aie-daemon] Error accepting connection: {}", err);
            }
        }
    }

    Ok(())
}

fn run_client(query: &str) {
    let start = Instant::now();
    let sock_path = get_socket_path();

    // Try connecting to background daemon first
    if let Ok(mut stream) = UnixStream::connect(&sock_path) {
        let _ = stream.set_read_timeout(Some(MODEL_IDLE_TIMEOUT));
        let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
        let mut full_query = query.to_string();
        full_query.push('\n');
        if stream.write_all(full_query.as_bytes()).is_ok() {
            let mut stdout = std::io::stdout();
            let mut buf = [0u8; 1024];
            loop {
                match stream.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => {
                        if stdout.write_all(&buf[..n]).and_then(|_| stdout.flush()).is_err() {
                            return;
                        }
                    }
                    Err(error) => {
                        eprintln!("AIE daemon response failed or timed out: {}", error);
                        process::exit(1);
                    }
                }
            }

            let elapsed = start.elapsed().as_millis();
            println!(
                "\n\n\x1b[2m⚡ Time taken: {}ms [Rust Socket Daemon]\x1b[0m",
                elapsed
            );
            return;
        }
    }

    // Direct fallback (daemon not running)
    let stdout = std::io::stdout();
    match query_ollama_stream(query, stdout) {
        Ok((tokens, _)) => {
            let elapsed = start.elapsed().as_millis();
            let tps = if elapsed > 0 { (tokens as u128 * 1000) / elapsed } else { 0 };
            println!(
                "\n\n\x1b[2m⚡ Time taken: {}ms ({} tokens, {} tok/s) [Rust Fast Streamer]\x1b[0m",
                elapsed, tokens, tps
            );
        }
        Err(err) => {
            eprintln!("\nError connecting to Ollama: {}", err);
            process::exit(1);
        }
    }
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        println!("AIE Rust Engine v0.1.0 (SimpleMode OS)");
        println!("Usage:");
        println!("  aie-daemon --daemon         Run resident background daemon");
        println!("  aie-daemon <query>          Execute query via daemon or direct stream");
        return;
    }

    if args[1] == "--daemon" {
        if let Err(e) = run_daemon() {
            eprintln!("Failed to start daemon: {}", e);
            process::exit(1);
        }
    } else {
        let query = args[1..].join(" ");
        run_client(&query);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn client_slots_are_bounded_and_released() {
        let active = Arc::new(AtomicUsize::new(0));
        let mut slots: Vec<_> = (0..MAX_CLIENTS).map(|_| ClientSlot::acquire(&active).unwrap()).collect();
        assert!(ClientSlot::acquire(&active).is_none());
        slots.pop();
        assert!(ClientSlot::acquire(&active).is_some());
        drop(slots);
        assert_eq!(active.load(Ordering::Acquire), 0);
    }

    #[test]
    fn lines_preserve_utf8_and_do_not_consume_the_next_line() {
        let mut reader = Cursor::new("hello 🦀\nnext\n".as_bytes());
        let mut line = String::new();
        assert!(read_bounded_line(&mut reader, &mut line, 32).unwrap() > 0);
        assert_eq!(line, "hello 🦀\n");
        read_bounded_line(&mut reader, &mut line, 32).unwrap();
        assert_eq!(line, "next\n");
    }

    #[test]
    fn unterminated_lines_are_bounded() {
        let mut reader = Cursor::new(vec![b'x'; 4096]);
        let mut line = String::new();
        let error = read_bounded_line(&mut reader, &mut line, 64).unwrap_err();
        assert_eq!(error.kind(), std::io::ErrorKind::InvalidData);
        assert_eq!(line.len(), 65);
    }

    #[test]
    fn json_control_characters_are_escaped() {
        assert_eq!(json_escape("\0\u{8}\n\t\"\\"), "\\u0000\\u0008\\n\\t\\\"\\\\");
    }
}
