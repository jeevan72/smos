#include <iostream>
#include <string>
#include <vector>
#include <unordered_set>
#include <algorithm>
#include <cstring>
#include <sstream>
#include <chrono>

extern "C" {

// Request classification: 0 = package_request, 1 = needs_model
int aie_classify_request(const char* text) {
    if (!text) return 1;
    
    std::string s(text);
    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c){ return std::tolower(c); });
    
    // Extract words
    std::vector<std::string> words;
    std::string current;
    for (char c : s) {
        if (std::isalnum((unsigned char)c)) {
            current += c;
        } else if (!current.empty()) {
            words.push_back(current);
            current.clear();
        }
    }
    if (!current.empty()) words.push_back(current);
    
    size_t idx = 0;
    if (idx < words.size() && words[idx] == "sudo") idx++;
    if (idx < words.size() && words[idx] == "apt") idx++;
    
    static const std::unordered_set<std::string> verbs = {
        "install", "remove", "uninstall", "purge", "update", "upgrade"
    };
    
    for (size_t i = idx; i < words.size(); ++i) {
        if (verbs.count(words[i])) return 0; // package_request
    }
    return 1; // needs_model
}

// Safety evaluation: 0 = SAFE, 1 = CONFIRM, 2 = BLOCK
int aie_evaluate_command(const char* cmd) {
    if (!cmd || strlen(cmd) == 0) return 2; // BLOCK
    
    std::string s(cmd);
    // Destructive keywords
    static const std::unordered_set<std::string> destructive = {
        "rm", "dd", "mkfs", "wipefs", "shutdown", "reboot", "poweroff", ":(){"
    };
    
    // Check shell pipes or redirects that might be dangerous
    if (s.find(" | ") != std::string::npos || s.find(" > ") != std::string::npos || s.find("sudo ") != std::string::npos) {
        // Check if it's an approved sudo apt command
        if (s.rfind("sudo apt ", 0) == 0 || s.rfind("sudo nala ", 0) == 0) {
            return 1; // CONFIRM
        }
        return 2; // BLOCK unrecognised privileged command
    }
    
    // Tokenize
    std::istringstream iss(s);
    std::string token;
    std::vector<std::string> tokens;
    while (iss >> token) {
        tokens.push_back(token);
    }
    
    if (tokens.empty()) return 2;
    
    for (const auto& t : tokens) {
        if (destructive.count(t) || t.rfind("mkfs.", 0) == 0) {
            return 1; // CONFIRM
        }
    }
    
    static const std::unordered_set<std::string> safe_heads = {
        "nmcli", "apt-cache", "df", "ls", "pwd", "clear", "nautilus", "simplemode-assistant", "cat", "echo", "which"
    };
    if (safe_heads.count(tokens[0])) {
        return 0; // SAFE
    }
    
    return 2; // BLOCK default
}

} // extern "C"
