use std::env;
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::process;
use std::thread;
use std::time::Instant;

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
            _ => out.push(c),
        }
    }
    out
}

fn query_ollama_stream<W: Write>(query: &str, mut output: W) -> Result<(usize, u128), Box<dyn std::error::Error>> {
    let start = Instant::now();
    let mut stream = TcpStream::connect("127.0.0.1:11434")?;

    let body = format!(
        r#"{{"model":"qwen2.5-coder:3b","prompt":"{}","stream":true,"options":{{"num_ctx":2048}},"keep_alive":-1}}"#,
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
        line.clear();
        if reader.read_line(&mut line)? == 0 {
            break;
        }
        if line == "\r\n" || line == "\n" {
            break;
        }
    }

    let mut token_count = 0;

    // Read json chunk per line
    loop {
        line.clear();
        if reader.read_line(&mut line)? == 0 {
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

fn handle_client(mut stream: UnixStream) {
    let mut reader = BufReader::new(stream.try_clone().unwrap());
    let mut query = String::new();
    if reader.read_line(&mut query).is_ok() {
        let query = query.trim();
        if !query.is_empty() {
            let _ = query_ollama_stream(query, &mut stream);
        }
    }
}

fn run_daemon() -> Result<(), Box<dyn std::error::Error>> {
    let sock_path = get_socket_path();
    if sock_path.exists() {
        let _ = fs::remove_file(&sock_path);
    }

    let listener = UnixListener::bind(&sock_path)?;
    println!("[aie-daemon] Listening on {}", sock_path.display());

    for stream in listener.incoming() {
        match stream {
            Ok(stream) => {
                thread::spawn(move || {
                    handle_client(stream);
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
        let mut full_query = query.to_string();
        full_query.push('\n');
        if stream.write_all(full_query.as_bytes()).is_ok() {
            let mut stdout = std::io::stdout();
            let mut buf = [0u8; 1024];
            while let Ok(n) = stream.read(&mut buf) {
                if n == 0 {
                    break;
                }
                let _ = stdout.write_all(&buf[..n]);
                let _ = stdout.flush();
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
