#include <iostream>
#include <string>
#include <vector>
#include <chrono>
#include <cstring>
#include <cerrno>
#include <unistd.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#include <netdb.h>

extern "C" {
int aie_classify_request(const char* text);
int aie_evaluate_command(const char* cmd);
}

// Simple JSON string escape
static std::string json_escape(const std::string& s) {
    std::string out;
    for (char c : s) {
        if (c == '"') out += "\\\"";
        else if (c == '\\') out += "\\\\";
        else if (c == '\b') out += "\\b";
        else if (c == '\f') out += "\\f";
        else if (c == '\n') out += "\\n";
        else if (c == '\r') out += "\\r";
        else if (c == '\t') out += "\\t";
        else if (static_cast<unsigned char>(c) < 0x20) {
            constexpr char hex[] = "0123456789abcdef";
            out += "\\u00";
            out += hex[(static_cast<unsigned char>(c) >> 4) & 0xf];
            out += hex[static_cast<unsigned char>(c) & 0xf];
        }
        else out += c;
    }
    return out;
}

int main(int argc, char* argv[]) {
    if (argc < 2) {
        std::cout << "AIE Native Engine (C++ Accelerated)\n";
        std::cout << "Usage: aie-native <query>\n";
        return 0;
    }

    std::string query;
    for (int i = 1; i < argc; ++i) {
        if (i > 1) query += " ";
        query += argv[i];
    }

    auto start_time = std::chrono::high_resolution_clock::now();

    // Check classification
    int kind = aie_classify_request(query.c_str());
    if (kind == 0) {
        std::cout << "[AIE Native Router] Detected package management query.\n";
    }

    // Connect to Ollama
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) {
        std::cerr << "Error: Cannot create socket.\n";
        return 1;
    }
    // Bound an unresponsive local server instead of blocking the terminal.
    timeval timeout{90, 0};
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));

    struct sockaddr_in serv_addr;
    serv_addr.sin_family = AF_INET;
    serv_addr.sin_port = htons(11434);
    serv_addr.sin_addr.s_addr = inet_addr("127.0.0.1");

    if (connect(sock, (struct sockaddr *)&serv_addr, sizeof(serv_addr)) < 0) {
        std::cerr << "Error: Ollama is not running on 127.0.0.1:11434.\n";
        close(sock);
        return 1;
    }

    // Construct JSON payload
    std::string body = "{\"model\":\"qwen2.5-coder:3b\",\"prompt\":\"" + json_escape(query) + 
                       "\",\"stream\":true,\"options\":{\"num_ctx\":2048},\"keep_alive\":\"5m\"}";

    std::string req = "POST /api/generate HTTP/1.1\r\n"
                      "Host: 127.0.0.1:11434\r\n"
                      "Content-Type: application/json\r\n"
                      "Content-Length: " + std::to_string(body.length()) + "\r\n"
                      "Connection: close\r\n\r\n" + body;

    size_t sent = 0;
    while (sent < req.size()) {
        ssize_t count = send(sock, req.data() + sent, req.size() - sent, MSG_NOSIGNAL);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) {
            std::cerr << "Error: Failed to send request to Ollama.\n";
            close(sock);
            return 1;
        }
        sent += static_cast<size_t>(count);
    }

    // Read and stream response
    char buffer[4096];
    bool in_headers = true;
    std::string line_buf;
    int token_count = 0;

    ssize_t bytes_read;
    while ((bytes_read = recv(sock, buffer, sizeof(buffer) - 1, 0)) > 0) {
        buffer[bytes_read] = '\0';
        for (ssize_t i = 0; i < bytes_read; ++i) {
            char c = buffer[i];
            if (line_buf.size() >= 1024 * 1024) {
                std::cerr << "Error: Ollama response line is too large.\n";
                close(sock);
                return 1;
            }
            if (in_headers) {
                line_buf += c;
                if (line_buf.size() >= 4 && line_buf.substr(line_buf.size() - 4) == "\r\n\r\n") {
                    in_headers = false;
                    line_buf.clear();
                }
                continue;
            }

            if (c == '\n') {
                // Parse line JSON chunk: {"response":"...", "done":false}
                size_t pos = line_buf.find("\"response\":\"");
                if (pos != std::string::npos) {
                    pos += 12;
                    std::string token;
                    bool escape = false;
                    for (size_t j = pos; j < line_buf.size(); ++j) {
                        if (escape) {
                            if (line_buf[j] == 'n') token += '\n';
                            else if (line_buf[j] == 't') token += '\t';
                            else if (line_buf[j] == '\"') token += '\"';
                            else if (line_buf[j] == '\\') token += '\\';
                            else token += line_buf[j];
                            escape = false;
                        } else if (line_buf[j] == '\\') {
                            escape = true;
                        } else if (line_buf[j] == '\"') {
                            break;
                        } else {
                            token += line_buf[j];
                        }
                    }
                    std::cout << token << std::flush;
                    token_count++;
                }
                line_buf.clear();
            } else {
                line_buf += c;
            }
        }
    }
    close(sock);
    if (bytes_read < 0) {
        std::cerr << "Error: Ollama response failed or timed out.\n";
        return 1;
    }

    auto end_time = std::chrono::high_resolution_clock::now();
    double total_ms = std::chrono::duration<double, std::milli>(end_time - start_time).count();

    std::cout << "\n\n\033[2m⚡ Time taken: " << (int)total_ms << "ms (" 
              << token_count << " tokens, " 
              << (total_ms > 0 ? (int)(token_count * 1000.0 / total_ms) : 0) 
              << " tok/s) [C++ Native Streamer]\033[0m\n";

    return 0;
}
