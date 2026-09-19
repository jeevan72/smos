# SimpleMode Evaluation Plan

Use this protocol to evaluate the Ubuntu-based prototype with 5–10 participants who are new to Linux, including at least two users who benefit from larger text or simplified guidance.

## Tasks

1. Choose an experience mode and familiar desktop layout.
2. Install one curated application through SimpleMode Hub.
3. Ask the assistant for help connecting to Wi-Fi.
4. Correct a misspelled terminal request such as `instal vlc` and decline or accept the proposed action.
5. Change the desktop mode and return to the hub.

## Measures

Record task-completion rate, completion time, help requests, incorrect actions, and a 1–5 confidence score after each task. Record the assistant's retrieval confidence, command-policy decision, and whether the optional local model was used.

## Success criteria

- At least 80% of participants complete the onboarding and help tasks without terminal instructions.
- No unconfirmed software-changing or destructive command is executed.
- Median onboarding time is below five minutes.
- Participants can explain where to find applications, settings, and help after one session.

## Technical measurements

Capture ISO boot time, idle memory use, SimpleMode Hub startup time, knowledge retrieval latency, optional Ollama response latency, and offline behavior with the network disabled.

## Local results recorder

Use the built-in recorder rather than collecting participant names or sending data online. Choose anonymous IDs such as `p01`.

```sh
python3 -m onboarding.evaluation --file evaluation-results.jsonl record \
  --participant p01 --task onboarding --success --seconds 180 --confidence 4 \
  --help-requests 1 --provider offline --notes "Found settings without help"

python3 -m onboarding.evaluation --file evaluation-results.jsonl summary
```

The JSONL file remains on the test machine. Do not store names, email addresses, passwords, or other personal data in the notes field.
