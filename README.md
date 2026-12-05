# A.S.U.R. — Personal AI Agent (Google ADK + Gemini)

A modular personal AI assistant built in Python using **Google Agent Development Kit (`google-adk`)** and the **Gemini API**.

## Capabilities

- **Web Search & Live Info**: Google Search grounding (via ADK `AgentTool`), live weather (`Open-Meteo`), and webpage text extraction.
- **System & PC Control**: Live CPU/RAM/disk/battery diagnostics, date/time, browser URL opener, allowlisted desktop app launcher (`notepad`, `calculator`, `explorer`, `chrome`, `edge`, `vscode`, `terminal`, etc.), and clipboard read/write.
- **Workspace File Management**: List directories, read line ranges, write/append files, and search filenames or text inside the configured workspace root.
- **Safe Shell Runner**: Blocks destructive command patterns and prompts for `[y/N]` terminal confirmation before executing commands.
- **Long-Term Memory & Persistent Chat History**:
  - Persistent JSON memory (`data/memory.json`) for facts, preferences, tasks, contacts, and notes, automatically injected into ASUR's context.
  - Persistent SQLite conversation sessions (`data/sessions.db`) so your chat history survives restarts and can be resumed anytime.
- **Text CLI + Natural Multilingual Voice Mode**:
  - Rich terminal UI with live tool status indicators.
  - Auto-stop silence detection mic capture (`/mic` or `/voice`) with native Gemini audio understanding (English, Hindi, Hinglish, and more).
  - Natural multilingual voice output via **Gemini TTS** (`gemini-3.8-flash-lite-tts`, with automatic offline `pyttsx3` fallback).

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

3. **Run ASUR (Rich CLI + Optional Voice)**:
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
| `/mic [manual]` | Record voice (auto-stops on silence, or `manual` to press Enter) |
| `/voice` | Toggle full voice mode (auto-stop mic + spoken output) |
| `/speak` | Toggle spoken TTS replies for text prompts |
| `/tts <gemini\|offline>` | Switch spoken voice engine |
| `/voice-name <voice>` | Set Gemini TTS voice (e.g., `Kore`, `Puck`, `Charon`, `Fenrir`) |
| `/memory` | View saved long-term memories |
| `/sessions` | List saved SQLite chat sessions |
| `/resume <id>` | Resume a previous session by ID prefix |
| `/clear` or `/new` | Start a fresh persistent session |
| `/status` | Show PC CPU, RAM, disk, and battery status |
| `/model <id>` | Switch Gemini model (e.g., `/model gemini-4-neon`) |
| `/help` | Show available commands |
| `/exit` | Exit ASUR |

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
