CXX ?= g++
CXXFLAGS ?= -O3 -std=c++17 -Wall -Wextra

all: smos-fetch-bin aie-native libaie_core.so

smos-fetch-bin: smos_fetch.cpp
	$(CXX) $(CXXFLAGS) $< -o $@

libaie_core.so: aie_core.cpp
	$(CXX) $(CXXFLAGS) -fPIC -shared $< -o $@

aie-native: aie_cli.cpp aie_core.cpp
	$(CXX) $(CXXFLAGS) $^ -o $@

clean:
	rm -f smos-fetch-bin aie-native libaie_core.so

install: all
	install -d $(HOME)/.local/bin
	install -m 755 smos-fetch-bin $(HOME)/.local/bin/smos-fetch
	ln -sfn $(HOME)/.local/bin/smos-fetch $(HOME)/.local/bin/fetch
	install -m 755 aie-native $(HOME)/.local/bin/aie-native

.PHONY: all clean install
