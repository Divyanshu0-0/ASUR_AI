# J.A.R.V.I.S. — Personal AI Agent (Google ADK + Gemini)

A modular, JARVIS-inspired personal AI assistant built in Python using **Google Agent Development Kit (`google-adk`)** and the **Gemini API**.

## Capabilities

- **Web Search & Live Info**: Google Search grounding (via ADK `AgentTool`), live weather (`Open-Meteo`), and webpage text extraction.
- **System & PC Control**: Live CPU/RAM/disk/battery diagnostics, date/time, browser URL opener, allowlisted desktop app launcher (`notepad`, `calculator`, `explorer`, `chrome`, `edge`, `vscode`, `terminal`, etc.), and clipboard read/write.
- **Workspace File Management**: List directories, read line ranges, write/append files, and search filenames or text inside the configured workspace root.
- **Safe Shell Runner**: Blocks destructive command patterns and prompts for `[y/N]` terminal confirmation before executing commands.
- **Long-Term Memory**: Persistent JSON memory (`data/memory.json`) for facts, preferences, tasks, contacts, and notes, automatically injected into JARVIS's context.
- **Text CLI + Optional Voice Mode**: Rich terminal UI with `/mic` push-to-talk (native Gemini audio understanding), `/voice` continuous voice mode, and `/speak` offline TTS replies (`pyttsx3`).

## Quick Start

1. **Open the project folder and activate the virtual environment**:
   ```powershell
   cd ASUR_AI
   .\.venv\Scripts\Activate.ps1
   ```

2. **Add your Gemini API key**:
   Copy `.env.example` to `.env` and set `GEMINI_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
   Get a key at [Google AI Studio](https://aistudio.google.com/apikey).

3. **Run JARVIS (Rich CLI + Optional Voice)**:
   ```powershell
   python main.py
   ```
   Or launch the built-in ADK Web UI:
   ```powershell
   adk web
   ```

## CLI Commands

| Command | Action |
|---|---|
| `/mic` | Record one push-to-talk voice request |
| `/voice` | Toggle full voice mode (mic input + spoken output) |
| `/speak` | Toggle spoken TTS replies for text prompts |
| `/memory` | View saved long-term memories |
| `/status` | Show PC CPU, RAM, disk, and battery status |
| `/model <id>` | Switch Gemini model (e.g. `/model gemini-2.5-pro`) |
| `/clear` | Start a new conversation session |
| `/help` | Show available commands |
| `/exit` | Exit JARVIS |

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
