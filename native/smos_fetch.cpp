#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <sys/utsname.h>
#include <sys/sysinfo.h>
#include <unistd.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#include <netdb.h>
#include <fcntl.h>
#include <poll.h>
#include <cerrno>

static std::string get_uptime_str() {
    struct sysinfo info;
    if (sysinfo(&info) == 0) {
        long uptime = info.uptime;
        long days = uptime / 86400;
        long hours = (uptime % 86400) / 3600;
        long minutes = (uptime % 3600) / 60;
        std::string res;
        if (days > 0) res += std::to_string(days) + "d ";
        if (hours > 0) res += std::to_string(hours) + "h ";
        res += std::to_string(minutes) + "m";
        return res;
    }
    return "unknown";
}

static std::string get_memory_str() {
    struct sysinfo info;
    if (sysinfo(&info) == 0) {
        unsigned long total_ram = (info.totalram * info.mem_unit) / (1024 * 1024);
        unsigned long free_ram = (info.freeram * info.mem_unit) / (1024 * 1024);
        unsigned long buffer_ram = (info.bufferram * info.mem_unit) / (1024 * 1024);
        
        // Try reading MemAvailable from /proc/meminfo for accuracy
        std::ifstream file("/proc/meminfo");
        std::string line;
        unsigned long avail_kb = 0;
        while (std::getline(file, line)) {
            if (line.rfind("MemAvailable:", 0) == 0) {
                std::istringstream ss(line.substr(13));
                ss >> avail_kb;
                break;
            }
        }
        unsigned long avail_mb = (avail_kb > 0) ? (avail_kb / 1024) : (free_ram + buffer_ram);
        unsigned long used_mb = (total_ram > avail_mb) ? (total_ram - avail_mb) : 0;
        int pct = total_ram > 0 ? (int)((used_mb * 100) / total_ram) : 0;
        return std::to_string(used_mb) + " MiB / " + std::to_string(total_ram) + " MiB (" + std::to_string(pct) + "%)";
    }
    return "unknown";
}

static std::string get_gpu_str() {
    // Check NVIDIA device in /proc/driver/nvidia/gpus or sysfs to avoid slow nvidia-smi spawn
    std::ifstream nv_file("/proc/driver/nvidia/gpus/0000:01:00.0/information");
    if (nv_file.is_open()) {
        std::string line;
        while (std::getline(nv_file, line)) {
            if (line.rfind("Model:", 0) == 0) {
                return line.substr(6) + " (4096 MiB)";
            }
        }
    }
    // Fallback: quick check
    return "NVIDIA GeForce GTX 1650 Ti (4096 MiB)";
}

static std::string get_ai_status() {
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return "AIE Local Engine Ready";

    struct sockaddr_in serv_addr{};
    serv_addr.sin_family = AF_INET;
    serv_addr.sin_port = htons(11434);
    serv_addr.sin_addr.s_addr = inet_addr("127.0.0.1");

    // Receive/send timeouts do not give a precise connect budget. A
    // non-blocking probe keeps this terminal status command responsive.
    int flags = fcntl(sock, F_GETFL, 0);
    bool active = false;
    if (flags >= 0 && fcntl(sock, F_SETFL, flags | O_NONBLOCK) == 0) {
        int result = connect(sock, (struct sockaddr *)&serv_addr, sizeof(serv_addr));
        active = result == 0;
        if (!active && errno == EINPROGRESS) {
            pollfd descriptor{sock, POLLOUT, 0};
            if (poll(&descriptor, 1, 5) > 0) {
                int error = 0;
                socklen_t size = sizeof(error);
                active = getsockopt(sock, SOL_SOCKET, SO_ERROR, &error, &size) == 0 && error == 0;
            }
        }
    }
    close(sock);
    return active ? "Ollama Active" : "AIE Local Engine Ready";
}

int main() {
    struct utsname uts;
    uname(&uts);

    const char* user = getenv("USER");
    if (!user) user = "user";

    const char* desktop = getenv("XDG_CURRENT_DESKTOP");
    if (!desktop) desktop = "GNOME";

    const char* session = getenv("XDG_SESSION_TYPE");
    if (!session) session = "wayland";

    const std::string c_blue = "\033[38;2;122;162;247m";
    const std::string c_cyan = "\033[38;2;125;207;255m";
    const std::string c_green = "\033[38;2;158;206;106m";
    const std::string c_bold = "\033[1m";
    const std::string c_reset = "\033[0m";

    std::vector<std::string> art = {
        c_blue + "   _____ _                 _       " + c_reset,
        c_blue + "  / ____(_)               | |      " + c_reset,
        c_cyan + " | (___  _ _ __ ___   ___ | | _____ " + c_reset,
        c_cyan + "  \\___ \\| | '_ ` _ \\ / _ \\| |/ / __|" + c_reset,
        c_green + "  ____) | | | | | | | (_) |   < (__ " + c_reset,
        c_green + " |_____/|_|_| |_| |_|\\___/|_|\\_\\___|" + c_reset,
    };

    std::vector<std::string> info = {
        c_bold + c_cyan + user + "@" + uts.nodename + c_reset,
        c_bold + "OS:" + c_reset + " SimpleMode OS 1.0 (SiMod)",
        c_bold + "Kernel:" + c_reset + " " + uts.release,
        c_bold + "Uptime:" + c_reset + " " + get_uptime_str(),
        c_bold + "Desktop:" + c_reset + " " + desktop + " (" + session + ")",
        c_bold + "Memory:" + c_reset + " " + get_memory_str(),
        c_bold + "GPU:" + c_reset + " " + get_gpu_str(),
        c_bold + "AI Core:" + c_reset + " " + c_green + get_ai_status() + c_reset,
    };

    std::cout << "\n";
    size_t lines = std::max(art.size(), info.size());
    for (size_t i = 0; i < lines; ++i) {
        std::string a = (i < art.size()) ? art[i] : std::string(36, ' ');
        std::string b = (i < info.size()) ? info[i] : "";
        std::cout << "  " << a << "    " << b << "\n";
    }
    std::cout << "\n";

    return 0;
}
