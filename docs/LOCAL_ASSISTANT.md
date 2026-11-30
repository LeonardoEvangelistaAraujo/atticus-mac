# Conversational assistant in this fork

Atticus can talk through a question, help with Mac tasks, manage Apple Calendar and Reminders, and save video production plans. Use the existing voice shortcut, typed input, or wake-word option. Follow-ups stay in the same conversation; close it or choose **Forget this conversation** to start fresh.

## Set up Ollama

1. Start Ollama and install a model. This fork starts new app installations with `qwen3:4b-instruct`; choose any installed model in **Settings → Intelligence → Local model**.
2. Choose **Ollama** as the AI provider. The default address is `http://localhost:11434`. The model field offers models installed on that server.
3. Choose **Natural** conversation for fuller replies and up to 20 recent turns over 24 hours. **Brief** keeps the original short replies and three-turn, ten-minute context. Saved conversation history remains available through Atticus's history tools.

Ollama connects directly through its `/api/chat` endpoint. Claude Code is not required for local conversations or helper actions. A model with vision capability is needed for questions about images; text-only models can read accessible window text.

## Voices and hands-free conversation

Open **Settings → Voice & Sound → Assistant voice** to choose an installed macOS voice. **Automatic** follows the system voice policy; **Test voice** previews the selection. More voices can be downloaded through macOS speech accessibility settings; relaunch Atticus after downloading them.

**Speech language** is separate from the interface language. Choose **Português (Brasil)** or **Português (Portugal)** for speech, dictation, and on-device wake-word recognition. The appropriate Apple speech model downloads on first use. For Brazilian Portuguese responses, choose an installed Brazilian voice such as **Luciana (Portuguese (Brazil))**. The assistant prefers Portuguese answers when a Portuguese speech language is selected; you can still request another response language.

Enable **Wake word**, say “Atticus,” wait for the listening cue, then ask your question. Wake-word listening uses the newer on-device SpeechAnalyzer on supported Macs, avoiding the older recognizer's “Siri and Dictation are disabled” failure. The older recognizer remains a fallback on unsupported hardware. **Listening status** shows whether listening is active, paused, preparing, or unavailable.

With wake word enabled, voice conversations started through either the wake word or the shortcut reopen listening after replies. Pause to send each message. Listening waits while Atticus speaks or works to avoid transcribing its own answer. Close the box to end the conversation; wake-word detection stays enabled. Speech and microphone access still require macOS permission.

New calendar events and reminders proposed by the conversational assistant show an exact confirmation preview before being saved. In hands-free mode, say **Yes** to create the displayed item or **No** to cancel. Ambiguous replies keep the preview pending. This prevents a small local model from silently creating events with invented dates or titles. Clarification questions include a local response-format example, and one malformed local reply is repaired before escalating to a cloud provider.

## Optional cloud help

**Cloud escalation** starts off. Select **Claude**, **Codex**, **Codex → Claude**, or **Claude → Codex**. Ollama always starts the conversation. If a model requests help or fails (including a missing CLI, sign-in problem, or empty response), the next selected service continues from the same conversation and action receipts. Each service is tried at most once in the chain, and a successful answer stops escalation. Ordinary conversation and scheduling start locally, regardless of request length. This setting authorizes sending the current conversation, attached text context, and action receipts to the selected services in order. Local-only means local model inference; requests for web information still use Atticus's web search and page reader.

Install and sign in to the selected CLI in Terminal first (`claude auth login` or `codex login`). Codex must support `exec --ignore-user-config --ignore-rules --ephemeral --output-schema`; update an older CLI if those flags are unavailable. You can also select Codex as the primary assistant. Cloud models propose actions; Atticus executes supported helpers through the same checks as local requests. Completed calendar, reminder and project mutations are reused within a turn if a model repeats the identical action. Cloud usage costs are reported as unknown rather than zero.

The existing Claude background-agent system, connected Claude tools, meeting AI summaries, and dictation cleanup keep their existing provider requirements. Ollama/Codex conversation mode supports Atticus's foreground Mac helpers; it does not provide an unrestricted shell or a new background coding agent.

## Things to say

- “Explain how I should prepare for a documentary interview.”
- “Remind me to charge the camera batteries tomorrow at nine.”
- “What is on my calendar Friday?”
- “Create a two-hour filming block Friday at ten.”
- “Rename my filming event to Studio interview and set the location to Studio B.”
- “Move the interview to three in the afternoon.”
- “Delete the filming block on Friday.”
- “Save a video project called Studio Tour, with script writing in pre-production, filming in production, editing and color in post-production, and uploading in delivery. Leave dates open.”
- “Mark the script task in that project done.”
- “Read my calendar and propose time blocks for the rest of that project next week.”

Calendar and reminder access use macOS privacy permissions on first use. Existing event/reminder edits and deletions show a confirmation card. Recurring calendar changes affect the selected occurrence. Timed reminders use the Reminders app's own alarms and syncing; Atticus need not stay running for their alerts.

Plans live in `~/.config/atticus/projects.json` with private file permissions. Tasks have stages, status, notes, optional start/end times and an optional linked calendar event ID. Custom stages work too. Saving a plan does **not** book time or create reminders. Ask to schedule it separately; the assistant should resolve dates and durations, check conflicts, and store event IDs after successful booking.

## Build and verification

From the repository, run `./build.sh` to compile, install and restart `~/Applications/Atticus.app`. It requires macOS 26 or newer and Xcode command line tools. It packages `atticus.py`, `assistant_runtime.py`, and `organizer.py` together.

Run `./check` for the repository's host-safe checks. New regression coverage lives in `tests/test_assistant_runtime.py` and `tests/test_organizer.py`, with calendar and settings checks in their existing modules. Tests use scratch configuration and fake calendar/reminder stores; they do not create personal events or reminders. Live local-model checks should also use a temporary `ATTICUS_DIR`.
