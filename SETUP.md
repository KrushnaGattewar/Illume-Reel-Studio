# Setup guide (step by step, for Windows)

This guide assumes you have never set up a project like this. Follow the parts in order and stop at **Part 5** if you only
want to try the dashboard with stand-in AI. Commands are typed in **PowerShell** (press the Windows key, type
`PowerShell`, press Enter). Lines starting with `#` are comments; do not type them.

Time needed: about 30-60 minutes, mostly downloads. Disk space: about 15 GB free (see "System requirements" in the README).

**What gets installed, and why**

| Part | What | Why | Required? |
|---|---|---|---|
| 2 | Python, FFmpeg, Chrome, Ollama (and Git) | run the studio, make video, draw animated scenes, write scripts | Yes |
| 4 | Python packages | the studio's libraries | Yes |
| 6A | PyTorch + Parler-TTS + Hugging Face access | the GPU voices (Rani, Divya, Rohit, Aman) | Only for those voices |
| 6B | Indus Pocket TTS folder | the CPU voice | Optional |
| 7 | Gemini key | optional cloud help | No |

---

## Part 1. Check your computer

- Windows 10 or 11, 64-bit.
- At least 8 GB RAM (16 GB recommended) and about 15 GB free disk space.
- For the GPU voices: an NVIDIA graphics card with 6 GB or more video memory. Without one, use the Indus voice (Part 6B).

To see your graphics card: press Ctrl+Shift+Esc, open **Performance**, and look at **GPU**.

## Part 2. Install the programs

### 2.1 Python (version 3.11 recommended)
1. Go to https://www.python.org/downloads/ and download Python 3.11 (3.10 to 3.12 also work).
2. Run the installer. On the first screen, **tick "Add python.exe to PATH"**, then press **Install Now**.
3. Close PowerShell, open a new one, and check:
   ```powershell
   python --version
   ```
   It should print `Python 3.11.x`. If Windows says Python was not found, reinstall and tick the PATH box.

### 2.2 Git (needed to download the project and, later, the Parler voice code)
1. Download from https://git-scm.com/download/win and install with the default options.
2. Open a new PowerShell and check: `git --version`

### 2.3 FFmpeg (does all the video and audio work)
```powershell
winget install Gyan.FFmpeg
```
Close PowerShell, open a new one, and check:
```powershell
ffmpeg -version
```
If `winget` is not available, download a "release build" from https://www.gyan.dev/ffmpeg/builds/, unzip it to
`C:\ffmpeg`, and add `C:\ffmpeg\bin` to your PATH (Windows search: "Edit the system environment variables" >
Environment Variables > Path > New).

### 2.4 Google Chrome
Install Chrome from https://www.google.com/chrome/ (Microsoft Edge also works). The studio uses it, hidden, to draw the
animated scenes.

### 2.5 Ollama (runs the local script-writing model)
1. Download from https://ollama.com/download and install. After installing, a llama icon appears in the system tray
   (bottom-right). Ollama must be running whenever you make a reel.
2. Download the script model (a few GB, one time):
   ```powershell
   ollama pull qwen3.5:4b
   ```
3. Check: `ollama list` should show `qwen3.5:4b`.

## Part 3. Get the project

Choose a folder for your projects, for example `D:\` or `C:\Projects`.

**With Git (recommended):**
```powershell
cd D:\
git clone https://github.com/YOUR-USERNAME/YOUR-REPO.git illume-reel-studio
cd illume-reel-studio
```
**Without Git:** on the repository page press the green **Code** button, then **Download ZIP**, extract it, and open
PowerShell in the extracted folder (in File Explorer, type `powershell` in the address bar and press Enter).

All following commands are run **inside this project folder** (the one that contains `app.py`).

## Part 4. Create the environment and install the packages

A "virtual environment" is a private folder of libraries for this project, so it does not interfere with other software.

```powershell
python -m venv .venv
.venv\Scripts\activate
```
Your prompt now starts with `(.venv)`. **You must run the `activate` line again every time you open a new PowerShell**
before using the studio.

If PowerShell says "running scripts is disabled", run this once, then try `activate` again:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Install the libraries (this takes a few minutes):
```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Part 5. First run in test mode (no AI models needed)

```powershell
python app.py --mock
```
Open the address it prints (normally http://127.0.0.1:7860) in your browser. You should see the dashboard with an orange
**TEST MODE** badge. In test mode the script and voice are stand-ins, so this only proves that the installation and the
video making work.

Try it: choose **Reel from screenshots**, type a project name and two features (one per line), upload the PNG files from
the `samples` folder, press **Write script**, then **Create reel**. A video should appear. Stop the studio with Ctrl+C
in PowerShell.

If this works, the basics are installed correctly. The next parts add the real voices.

## Part 6. Install a real voice

You need at least one. **Choose A if you have an NVIDIA GPU with 6 GB or more; otherwise choose B.**

### Part 6A. Parler voices (GPU): Rani, Divya, Rohit, Aman

**Step 1: install PyTorch with GPU support.** Go to https://pytorch.org/get-started/locally/, choose *Windows, Pip,
Python, CUDA*, and copy the command it shows. For recent NVIDIA cards it looks like the line below. Install
`torchaudio` at the same time, because the Parler code needs it and it must match `torch`:
```powershell
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
```
Check that PyTorch sees your GPU:
```powershell
python -c "import torch; print(torch.cuda.is_available())"
```
It must print `True`. If it prints `False`, update your NVIDIA driver (https://www.nvidia.com/Download/index.aspx) and
repeat step 1.

**Step 2: install the Parler-TTS code** (this needs Git from Part 2.2).

> **Do not use the one-line `pip install git+https://github.com/huggingface/parler-tts.git`.** It clones a helper
> package from GitHub in a way that can hang for 15 minutes or more with no output, and an interrupted install can
> leave packages half-removed. The steps below install the same pieces one at a time. They were tested on Windows
> with Python 3.11 and finish in a few minutes.

Run these in the same PowerShell window, with `(.venv)` showing, one block at a time:
```powershell
pip install transformers==4.46.1 sentencepiece
git clone --depth 1 https://github.com/descriptinc/audiotools $env:TEMP\audiotools
pip install --no-deps $env:TEMP\audiotools
pip install --no-deps descript-audio-codec==1.0.0 argbind==0.3.9 julius==0.2.8 pyloudnorm==0.2.0 ffmpy==1.0.0
pip install --no-deps git+https://github.com/huggingface/parler-tts.git
pip install flatten-dict librosa soundfile rich matplotlib markdown2 pystoi torch-stoi randomname tensorboard ipython protobuf importlib-resources
pip install -r requirements.txt
python -c "import parler_tts; print('parler ok')"
```
Expected timing: the `audiotools` clone takes seconds, and building it takes about a minute with no output. That quiet
minute is normal. The last line must print `parler ok`.

- If it says `No module named X`, run `pip install X` and run the last line again.
- If a step shows no progress and no network activity (Task Manager > Performance) for 5 minutes, press Ctrl+C, end
  any leftover `git.exe` in Task Manager, and run that step again.
- If you ever see `No module named 'torch'` after an interrupted install, repeat Step 1, then run
  `pip install -r requirements.txt`.
- If `git clone` itself is slow or fails, your network or a VPN/firewall is blocking GitHub. Test it with
  `git ls-remote https://github.com/descriptinc/audiotools` (it should answer within seconds).

**Step 3: create a free Hugging Face account and accept the model's licence.** The voice model is not part of this
project; it belongs to its authors and is downloaded from Hugging Face.
1. Create an account at https://huggingface.co/join and confirm your email.
2. Open the model page: https://huggingface.co/ai4bharat/indic-parler-tts
3. **Read the licence and terms** shown on that page. If the page asks you to agree before you can access the files
   (a box such as "You need to agree to share your contact information to access this model"), press
   **Agree and access repository**. This is how you accept the licence. If you do not agree, do not use that voice.
4. Create an access token: https://huggingface.co/settings/tokens > **Create new token** > type **Read** > give it a
   name > **Create**. Copy the token (it starts with `hf_`).
5. Log in from PowerShell:
   ```powershell
   huggingface-cli login
   ```
   Paste the token when asked (nothing appears while you paste; that is normal), press Enter, and answer `n` to the
   question about git credentials. (Newer versions also accept `hf auth login`.)

   **Keep the token private. Never put it in a file in this project, a screenshot, an issue or a chat.**

The first time you use a Parler voice the studio downloads the model (several GB) to
`C:\Users\<you>\.cache\huggingface`. This takes a while once and is then reused.

### Part 6B. Indus Pocket TTS (CPU voice, Hindi and Hinglish)

This voice runs on the processor and needs no graphics card. It is not included in this project; you download it
yourself from Hugging Face: https://huggingface.co/Indus-Labs/indus-pocket-tts

**Licence and use.** Read the model page first. The voice weights are **CC-BY-4.0** (you may use them, including
commercially, if you give credit to the authors: Indus Labs, derived from Kyutai's Pocket TTS), the scripts are MIT, and
the model inherits Kyutai's **prohibited-use terms**: do not use it to impersonate anyone, for fraud or deceptive calls,
or to mislead listeners about whether they are hearing a machine. See `THIRD_PARTY_NOTICES.md`.

1. Install the runtime (with `(.venv)` showing). If you already installed PyTorch with GPU support in Part 6A, **do not**
   install the CPU-only PyTorch from the model page; the one you have works:
   ```powershell
   pip install "pocket-tts @ git+https://github.com/kyutai-labs/pocket-tts@0c2db3b" huggingface_hub
   ```
   If you do not have PyTorch at all (no GPU, no Part 6A), install the CPU version first:
   `pip install torch --index-url https://download.pytorch.org/whl/cpu`.
   Like Part 6A, this downloads code from GitHub and can look frozen for a few minutes. The model page asks for this
   exact commit (`0c2db3b`), so keep it.
2. Download the voice into a folder named **`indus-pocket-tts`** placed **next to `app.py`**. Run this from the project
   folder:
   ```powershell
   hf download Indus-Labs/indus-pocket-tts --local-dir indus-pocket-tts
   ```
   (If `hf` is not found, use `huggingface-cli download Indus-Labs/indus-pocket-tts --local-dir indus-pocket-tts`.)
   You should get:
   ```
   illume-reel-studio\
     app.py
     indus-pocket-tts\
       speak.py
       config.yaml
       voices\ ...
       normalizer\ ...
   ```
3. Test it from the project folder:
   ```powershell
   python indus-pocket-tts\speak.py "नमस्ते, यह एक टेस्ट है।" test.wav --int8
   ```
   A file `test.wav` should appear. (Delete it afterwards.) The first run is slower while the model loads.

If your Indus folder lives somewhere else, set its location once: `setx INDUS_DIR "D:\path\to\indus-pocket-tts"`,
then close and reopen PowerShell.

## Part 7. Optional: Google Gemini

Gemini is **not needed**. It is an optional helper for polishing scripts, reading a free-form master prompt and
describing blurred screenshots. The studio never uses it unless you tick a Gemini box or press a Gemini button, and it
falls back to the local model if Gemini is unavailable.

**Privacy note:** on Google's free tier, content you send may be used by Google to improve its products and may be reviewed
by people. The studio therefore sends only text, or screenshots that you have blurred and approved. Do not send private
material.

1. Go to https://aistudio.google.com/, sign in, press **Get API key** and create a key. Copy it.
2. Store it as a Windows environment variable (the key is then **not** stored in any project file):
   ```powershell
   setx GEMINI_API_KEY "paste-your-key-here"
   ```
3. Close PowerShell and open a new one (the variable is only visible to new windows).
4. In the dashboard, open **Gemini connection** and press **Check (free)**. It should say CONNECTED.

**Why does the app say a key is found from the start?** The studio reads the `GEMINI_API_KEY` variable from your
Windows environment whenever it starts, and `setx` stores it permanently for your Windows account, so every new window
sees it. The key is not in this project's files, and "key found" only means "a key exists on this computer": it is
sent to Google only when you switch Gemini on.

To see, change or remove it:
```powershell
[Environment]::GetEnvironmentVariable("GEMINI_API_KEY", "User")                 # show it (keep it private!)
[Environment]::SetEnvironmentVariable("GEMINI_API_KEY", $null, "User")          # remove it for good
```
Close and reopen PowerShell after removing it. To use a key for a single session only, run
`$env:GEMINI_API_KEY = "your-key"` in the window you start the studio from.

## Part 8. Check everything

Double-click `check_system.bat`, or in the dashboard open **System check** and press **Run check**. Each line shows:

- ✅ ready
- ❌ required and missing: fix it before making a reel (the line says how)
- ⚠️ optional and missing: fine to ignore

| Line | If it is not ready |
|---|---|
| FFmpeg (video) | Part 2.3 |
| Ollama + script model | Open the Ollama app, then Part 2.5 step 2 |
| Browser for animated scenes | Part 2.4 |
| Indus voice | Part 6B (optional) |
| Rani voice (GPU) | Part 6A (optional) |
| Blur tool (OCR) | `pip install rapidocr-onnxruntime` |
| Gemini key | Part 7 (optional) |

## Part 9. Start the studio and make your first real reel

1. Make sure the Ollama app is running (llama icon in the tray).
2. In the project folder:
   ```powershell
   .venv\Scripts\activate
   python app.py
   ```
   (or double-click `run_app.bat`, which does both). Optional: double-click `make_shortcut.bat` for a Desktop shortcut.
3. Your browser opens the dashboard. In the right panel choose the language and a voice, then press **Preview voice**.
4. Choose what to make at the top, add your content on the left, press **Write script** (or **Read the prompt**), check the
   lines (press **Hear** to listen), then press **Create reel**. See "Using the dashboard" in the README.

The first reel is the slowest: models load for the first time. Later reels are faster.

## Part 10. Troubleshooting

| Problem | What to do |
|---|---|
| `python` is not recognized | Reinstall Python and tick "Add python.exe to PATH" (Part 2.1), then open a new PowerShell |
| `activate` is blocked | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again |
| `pip install` fails with a build error | Check `python --version` (use 3.10-3.12), run `python -m pip install --upgrade pip`, retry |
| `git` is not recognized | Install Git (Part 2.2) and open a new PowerShell |
| `ffmpeg` is not recognized | Part 2.3; close and reopen PowerShell after installing |
| Ollama errors or "cannot reach Ollama" | Start the Ollama app; run `ollama list`; run `ollama pull qwen3.5:4b` |
| Hugging Face error 401 or "gated repo" | You have not accepted the licence or are not logged in: Part 6A step 3 |
| `torch.cuda.is_available()` is False | Update the NVIDIA driver and reinstall PyTorch with the CUDA command (Part 6A step 1) |
| "CUDA out of memory" | Close other programs that use the GPU (games, browsers with video); try again |
| Cannot find empty port 7860 | The studio is already open in another window. Close it, or use the new port it prints |
| Video has no sound in VS Code preview | VS Code cannot play AAC audio; open the file in VLC or a browser |
| Nothing happens for several minutes | Look at the progress text for the last line, check Ollama is running, then see `docs/02_Technical_Deep_Dive.md` |

When asking for help, include the output of **System check** and the progress text. **Never include your API key or
Hugging Face token.**

## Part 11. Where things are stored, updating, uninstalling

| What | Where |
|---|---|
| Your reels and temporary files | `work\` inside the project folder (safe to delete) |
| Voice previews | `voice_previews\` (safe to delete) |
| Brand kits you save | `brandkits\` |
| Hugging Face voice model | `C:\Users\<you>\.cache\huggingface` |
| Ollama models | managed by Ollama (`ollama list`, `ollama rm qwen3.5:4b`) |
| Gemini usage counter | `work\gemini_usage.json` |

**Update:** `git pull`, then `pip install -r requirements.txt`.

**Uninstall:** delete the project folder, run `ollama rm qwen3.5:4b`, delete the Hugging Face cache folder if you want the
space back, and remove `GEMINI_API_KEY` as shown in Part 7.