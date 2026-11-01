# tts-stt

Two small command-line tools. `speak.py` turns text into an mp3 with Gemini text-to-speech. `listen.py` turns an audio file into text with Whisper. Each prints its result on stdout, so another program can call it and capture the output. A few more scripts play audio in a Discord voice channel.

```bash
$ python speak.py "Hello there"
/home/alice/tts-stt/output/tmpk3j9x2q1.mp3

$ python listen.py clip.ogg
Hello there.
```

| Script | What it does |
|---|---|
| `speak.py` | Text to an mp3 in `output/`. Prints the path. |
| `listen.py` | Audio file to a transcript. Prints the text. |
| `list_voices.py` | Lists the Gemini voices. Takes an optional keyword to filter by, such as an accent or a language. |
| `voice_play.py` | Plays an mp3 in the voice channel a chosen Discord user is in. |
| `voice_mode.py` | Pairs text channels with voice channels and speaks into them when an allowed person is there. |

## Setup

You need Python 3.10 or newer, a Gemini API key, and `ffmpeg` on the `PATH`. `speak.py` uses ffmpeg to encode the mp3 and change the tempo, and the Discord scripts use it to play audio.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp env.example .env   # then fill in GEMINI_API_KEY
```

`listen.py` also needs a transcriber: a running [whisper-service](https://github.com/jeffbai996/whisper-service), or the `whisper` command (`brew install openai-whisper` on a Mac, `pip3 install openai-whisper` on Linux).

## Usage

```bash
python speak.py "Some text" --voice <voice_name> --model <model>
python listen.py /path/to/audio.ogg --model base --language en
python list_voices.py glasgow
python voice_play.py /path/to/file.mp3 --user-id <discord_user_id>
```

By default `speak.py` uses the `puck` voice, so set `TTS_VOICE` for a voice of your own. Every voice speaks every language, and the accent comes from the voice, so pick a regional one with `list_voices.py`. Text that is more than 30% Chinese uses `TTS_VOICE_ZH` if that is set.

`listen.py` tries a resident whisper server first, because loading a model costs seconds on every clip and a running server has already paid that. It sends the server the path of the file, not the audio, so the server must be on the same machine. If nothing answers, it runs the `whisper` command. A server that is down costs time but never a transcript. Set `STT_SERVICE_URL=` to nothing to always use the command. `--model` only affects the command, which writes into `transcripts/` and cleans up after each run.

## Discord voice

`voice_play.py` logs in as a bot, finds the voice channel that `DISCORD_USER_ID` is in on the `DISCORD_GUILD_ID` server, plays the file and leaves. It also needs `DISCORD_BOT_TOKEN`.

`voice_mode.py` lets a text-only bot speak. You pair a text channel with a voice channel and list the people whose presence allows it. The bot speaks only when one of them is in the voice channel.

```bash
python voice_mode.py channels                        # list servers and their voice channels
python voice_mode.py check <text_channel_id>          # is voice mode active for this channel?
python voice_mode.py play <text_channel_id> <mp3>     # join the paired channel, play, leave
python voice_mode.py say <text_channel_id> "text"     # synthesize and play, with no mp3 file
```

Every command prints one JSON object. `play` and `say` check who is in the channel again just before they join, so an old `check` cannot send the bot into an empty room. Discord allows a bot one voice connection per server, and a second would cut the first off mid-sentence, so calls for the same channel take a file lock and wait their turn. `say` synthesizes the audio while the bot connects and plays it from memory once the download finishes, because a live stream stuttered whenever a chunk came late. It uses `TTS_VOICE` from `.env` unless `--voice` names another.

The config is a local JSON file, gitignored:

```json
{
  "allow_user_ids": ["123456789012345678"],
  "pairs": { "<text_channel_id>": "<voice_channel_id>" }
}
```

It is read from `VOICE_MODE_CONFIG` if that is set, then from `$CLAUDE_CONFIG_DIR/voice_mode.json` if that file exists, then from `voice_mode.json` next to the script. Several bots can share one checkout this way and each keep its own pairing. `"enabled": false` makes `check`, `play` and `say` answer that voice mode is off, without connecting. `"token_file"` names an env-format file holding `DISCORD_BOT_TOKEN`, so the token need not be copied into `.env`. The script uses `fcntl`, so it runs on Linux and macOS only.

## Configuration

Settings live in `.env`, and `env.example` lists the common ones. Each instance can have its own `.env`, and so its own voice.

| Variable | Default | What it sets |
|---|---|---|
| `GEMINI_API_KEY` | none | Required for speech |
| `TTS_VOICE`, `TTS_VOICE_ZH` | `puck`, none | The voice, and the one for mostly Chinese text |
| `TTS_MODEL` | `gemini-3.8-flash-tts` | The model. `gemini-3.8-flash-lite-tts` is faster and cheaper. |
| `TTS_SPEED` | `1.05` | Tempo, applied with ffmpeg |
| `STT_MODEL`, `STT_LANGUAGE` | `base`, `en` | Whisper model and language code |
| `STT_OUTPUT_DIR` | `transcripts/` | Scratch folder for the `whisper` command |
| `STT_SERVICE_URL`, `STT_SERVICE_TIMEOUT` | `http://127.0.0.1:8771`, `300` | The resident server, and seconds to wait for it |
| `VOICE_MODE_TIMEOUT_S` | `30` | Time limit on a Discord connection and its action |

## Tests

```bash
python -m pytest -m "not slow"
```

The tests use a fake Gemini client and need no key. The slow test runs the real `whisper` command.

## License

MIT. See [LICENSE](LICENSE).
