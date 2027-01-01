#!/usr/bin/env python3
"""`ttt <cmd> --help`: one command's usage, wrapped to the terminal.

Layout for a narrow (phone) terminal: the command or flag on its own line, its
description indented below. Never two columns. The one-screen index is usage()
in `ttt`.
"""
import os
import re
import shutil
import sys
import textwrap

SMART = ("--think", "Let the model reason before it answers. When no chat model is loaded, it "
                    "loads a reasoning model (smart). When another chat model is loaded, load one "
                    "first: ttt load smart. --no-think turns reasoning off for this call, also "
                    "when the setting chat.think is on. --smart is the older name of --think. "
                    "--fast is the opposite: no reasoning and, when no chat model is loaded, "
                    "the fast model, also over the settings model and chat.think. Of these "
                    "flags, the last one wins.")
MAXTOKENS = ("--max-tokens N", "The limit of the answer, in tokens. Default: the setting "
                             "chat.max_tokens, else a limit of the command's own. An answer "
                             "that the limit cut gives one warning line.")
AS = ("--as plain|rich|html|json", "How the text looks. plain (the default): as written. rich: "
                                  "laid out for a terminal; into a pipe or a file it is plain. "
                                  "html: one whole page on stdout. json: the command's --json, "
                                  "else one object with the text in result. rich and html take "
                                  "one input.")
CUTOFF = ("-x, --cutoff ok|warn|error|fail", "What an answer that the limit cut does. ok: nothing. "
          "warn: a warning. error (the default): the warning and exit code 4; the answer is "
          "still printed. fail: as error, and no answer. -q hides the warning. The setting "
          "chat.cutoff gives the default.")
ATTACH = ("-a, --attach FILE", "Send FILE with the text. A text file goes into the message "
          "with its name. A picture (png, jpg, jpeg, webp, gif, bmp) goes to a model that reads "
          "pictures; when a text-only model is loaded, ttt loads a picture model in its "
          "place and says so. Give it more than once for more files. A word of the typed "
          "text that starts with @./ attaches that file too (@path): a file in the current "
          "folder or below it, no part of the path starting with a dot. Use -a for another "
          "file. Text from stdin, --text, --file or a template, and the words after --, are "
          "never searched for @path.")
JSON = ("--json", "Machine-readable output.")
OUT = ("--out FILE", "Where to write the result.")
PLAY = ("--play", "Play the audio when it is ready.")
VOLUME = ("--volume N", "With --play: how loud, 0 to 100, like your desktop's volume slider "
                        "(default: TTT_VOLUME, else 100). The saved file is not changed.")
MODEL = ("-m, --model ID", "Use this model, not the default one. --model-list prints the "
                       "models for this command that are installed, and stops.")
CHATMODEL = ("-m, --model ID", "Ask this chat model, not the one that is loaded: an id, an alias or "
                           "a role (fast, smart, coder). If it is not loaded, ttt loads it. "
                           "--model-list prints the chat models that are installed, first "
                           "the one that this command would use, and stops.")
AGENT = ("-A, --agent NAME|FILE",
         "Use an agent: one markdown file whose text is the system prompt. Its first lines "
         "can name a model: and a template:. --model and -T on the command line win over "
         "them. NAME is agents/NAME.md in the ttt config directory, or an agent that ships "
         "with ttt; a value with a / is a file. Its mcp: line gives the model tools, as -M "
         "does. The agents code and librarian ship with ttt, for ttt ask only: they are "
         "ask --code and ask --librarian. --agent-list prints the agents, and stops.")
MCP = ("-M, --mcp NAME|FILE",
       "Give the model tools: the servers of an MCP file (a JSON file with an mcpServers "
       "map). NAME is mcp/NAME.json in the ttt config directory; a value with a / is a "
       "file. You can give -M more than once. An MCP file starts programs: use one from a "
       "place that you trust. A server does not get the device key. With tools the answer "
       "is printed when it is complete, not as it arrives. It needs fastmcp.")
MAXSTEPS = ("--max-steps N",
            "With tools: ask the model at most N times (default: TTT_MAX_STEPS, then the "
            "agent's max_steps:, then the tools.max_steps setting, then 12). With no "
            "answer after N, the exit code is 1.")
STDIN = "TEXT can be an argument, - for stdin, --text TEXT, or --file FILE."
# The input set. EACH: one result for each input. JOINED: the inputs are one text.
EACH = (" With more than one input, there is one result for each, in the order --text, "
        "--file, --batch, TEXT; a line --- parts the results.")
JOINED = " With more than one input, they are one text, with a blank line between them."
MEDIA = (" With more than one input, there is one file for each, and stdout gets the paths: "
         "--out NAME.EXT gives NAME-1.EXT, NAME-2.EXT.")
IN_TEXT = ("--text TEXT", "One input. Give it again for more.")
IN_FILE = ("--file FILE", "The whole file is one input. Give it again for more. FILE can be - for stdin.")
IN_BATCH = ("--batch FILE", "Each line of FILE that is not empty is an input. FILE can be - for stdin.")
IN_FORMAT = ("--batch-format NAME",
             "lines (default), jsonl (each line a JSON string, or an object with a text "
             "field) or yaml (a line that is --- parts the inputs; an input can be many "
             "lines). jsonl and yaml also read the records of --json and --yaml: the "
             "input is then the result of the record.")
RECORDS = ("--json", "One JSON object on a line for each input: n, label, text and result. "
                     "An input that the device refused has error, and no result.")
YAML = ("--yaml", "As --json, but one YAML document for each input, with a line --- "
                  "between them. The texts stay readable.")
ONE_REFUSED = (" When the device refuses one input (too long, for example), its result is "
               "ERROR, a tab and its label; the run goes on, and the exit code is 1.")
RESTORE = ("-R, --restore", "Afterwards, unload this model and load again what the device "
                            "unloaded for it. TTT_RESTORE=1 does this every time.")
STAYS = (" The model it loads stays loaded. If the device unloads other models to fit it, "
         "ttt names them.")
LOADS = " When no chat model is loaded, it loads one (%s)."
FAST, CODER = LOADS % "fast", LOADS % "coder"
VENDOR = "Runs the vendor CLI on the selected device and exits with its code."

TEMPLATE = ("-T, --template NAME|FILE",
            "Put the text where the template says {{input}}, or after it when it has no "
            "{{input}}. NAME is templates/NAME.md in the ttt config directory "
            "($XDG_CONFIG_HOME/ttt, or .config/ttt in your home). A value with a / is a file: ./card.md is card.md in this "
            "folder. A file here is never found by its bare name.")
# -T is plain text work on these: no model reads the template itself.
TEMPLATE_EACH = ("-T, --template NAME|FILE",
                 "Put each text where the template says {{input}} (embed: each item; "
                 "rerank: each candidate, not the query). NAME and FILE: see ttt prompt --help.")

# command: (usage lines, description, [(flag, description)])
HELP = {
    "ask": (["ttt ask TEXT"],
            "Ask the loaded chat model a question. " + STDIN + FAST, [
                ("--code [DIR]", "Ask about the code in DIR (default: this directory). "
                                 "Needs squackit, a python with fastmcp (squackit's, "
                                 "or TTT_CODE_PY), and bwrap. squackit runs in a jail, "
                                 "with no network, on a copy of DIR; DIR is only read. "
                                 "The copy is up to 200 MB of tar, in RAM or under "
                                 "$TMPDIR; its tmpfs in the jail may grow 1024 MB "
                                 "past the copy's size."),
                ("--librarian", "Ask a tiibrarian document corpus. Needs duckdb. The "
                                "passages are real; claims about them are not checked."),
                ("--topk N", "With --librarian: passages to retrieve."),
                ("--chars N", "With --librarian: longest passage."),
                ("--corpus FILE", "With --librarian: tiibrarian's paths file."),
                ("--raw", "With --librarian: show the passages only."),
                ATTACH, CHATMODEL, SMART, MAXTOKENS, CUTOFF, AS]),
    "prompt": (["ttt prompt [TEXT]"],
               "Text in, text out, for pipes. Reads stdin when there is no argument." + FAST, [
                   TEMPLATE, ATTACH,
                   ("--dialog", "Ask and answer as ttt dialog does, with its --as and --via."),
                   AS,
                   ("--as plain|rich", "With --dialog: see ttt dialog."),
                   ("--via zenity|terminal|browser|tk", "With --dialog: see ttt dialog."),
                   CHATMODEL]),
    "chat": (["ttt chat [-t THREAD] [TEXT]", "ttt chat new [--name=NAME]", "ttt chat list [--all]",
              "ttt chat save [THREAD] [FILE]", "ttt chat rename OLD NEW", "ttt chat delete [THREAD]",
              "ttt chat clear [THREAD]", "ttt chat rewind [N]", "ttt chat edit [THREAD]",
              "ttt chat unset KEY..."],
             "A conversation that continues: each call sends the earlier turns of its thread "
             "and stores the new one. Each terminal (the tmux session, else the terminal's own "
             "session) has a current thread; with no -t, a call continues it. A thread keeps "
             "its settings: -A, -m, --think, -M, --max-steps, -C and --device stay until a "
             "call gives another value, and unset clears them (agent, model, smart, mcp, "
             "max-steps, config, device, all). A call with settings and no text stores them "
             "and sends nothing; ttt chat alone prints the thread. Threads are temporary: "
             "they are in ttt's run-time directory and go when their terminal is gone. save "
             "copies one to a file (with no FILE, to chats/ in ttt's state directory); rename, "
             "delete, clear (remove the messages) and rewind (remove the last N turns, 1 if "
             "not given) change one; edit opens it in $VISUAL or $EDITOR; list shows the "
             "threads of this terminal. A failed call or a ctrl-c stores nothing. To send a "
             "word such as list as a message: ttt chat -- list. A value of a variable whose "
             "name is a secret (KEY, TOKEN, SECRET, PASSW and more; the secrets.scrub and tools.deny "
             "settings) is replaced by [NAME] before a text is sent or stored." + FAST, [
                 ("-t, --thread THREAD",
                  "The thread: N is thread N of this terminal (made if it is not there), + a "
                  "new thread, +NAME a new thread with a name, - the thread before, NAME a "
                  "thread by its full name (work-3), and a value with a / a transcript file, "
                  "which ttt never removes."),
                 ("-Y, --trusted",
                  "Let the settings of a transcript file act, and sign them. A transcript "
                  "file can name an agent, MCP files, a config or a device: those start "
                  "programs or say where your text goes. ttt lets such a setting act by itself "
                  "only when it is a name of your own config, when ttt wrote it for you (ttt "
                  "signs what it writes), or when this call gives it again. Else ttt stops."),
                 ("-U, --untrusted", "Go on without the settings of the transcript file."),
                 ("--trust VALUE",
                  "The policy: known (default, as above), ask (a question on the terminal), "
                  "warn (one line, then go on), all, none, or a list of agent, mcp, config, "
                  "device that may act. The chat.trust setting gives the default."),
                 ("--all", "With list: the threads of every terminal."),
                 ("--force", "With save: write over a file that exists."),
                 TEMPLATE, SMART, MAXTOKENS, CUTOFF, AS]),
    "dialog": (["ttt dialog [TEXT]"],
               "Like prompt, for a person: it asks when you give no text, and it shows the "
               "answer. The answer is written once: when a window shows it, a terminal "
               "gets no second copy. A pipe or a file still gets the answer as "
               "the model wrote it, so a dialog also works in a pipe." + FAST, [
                   ("--out FILE", "Also write the answer to FILE. Stdout then gets it only "
                                  "with --via terminal."),
                   TEMPLATE, ATTACH,
                   ("--as plain|rich", "plain (the default) shows the answer as written. rich "
                    "lays it out: headings, lists, tables, code. The layout comes from "
                    "duckeye, else from the Python rich module."),
                   ("--via zenity|terminal|browser|tk", "Where the answer is shown. With no "
                    "--via: zenity when there is a display and zenity, else tkinter, else the terminal. "
                    "browser makes one HTML page and opens it (xdg-open, or the program in "
                    "TTT_OPENER). tk needs the python3-tk package. A --via that cannot work "
                    "is an error; the default never is."),
                   ("--choices TEXT", "Give it two times or more, with the question as TEXT: "
                    "the dialog shows the choices and prints the one you pick. No model is "
                    "asked. Cancel is exit 1. --via takes zenity, terminal or tk here."),
                   ("--other", "With --choices: also take an answer that you type."),
                   CHATMODEL, JSON]),
    "options": (["ttt options QUESTION"],
                "The model lays out 2 to 5 choices for a question: a label for each, and one "
                "line on what it costs or gives. A pipe gets number, label and line with tabs "
                "between them. " + STDIN + FAST, [
                    ("-n N", "Ask for exactly N choices, 2 to 9."),
                    ("-T, --template NAME|FILE", "Text that the model reads with the question, "
                     "such as what is in the pantry. The question goes where the template says "
                     "{{input}}, or after it. NAME and FILE: see ttt prompt --help."),
                    ("--pick", "Show the choices and ask for one. The output is the label you "
                     "pick, so `ttt options Q --pick | next` works. Cancel is exit 1."),
                    ("--other", "With --pick: also take an answer that you type."),
                    ("--via zenity|terminal|tk", "With --pick: where to ask. With no --via, the "
                     "first that works: zenity, tkinter, the terminal."),
                    ("--json", "The list as JSON objects with label and detail. With --pick, "
                     "the picked object. With more than one input: one JSON object on a "
                     "line for each (n, label, text, result), and the result is the list."),
                    CHATMODEL, SMART, MAXTOKENS, CUTOFF, AS]),
    "code": (["ttt code TEXT"], "Ask the device to write code. " + STDIN + CODER, [SMART, MAXTOKENS, CUTOFF, AS]),
    "review": (["ttt review FILE"],
               "A first-pass code review of one file: real defects, with line numbers. "
               "FILE can be - for stdin." + CODER, [SMART, MAXTOKENS, CUTOFF, AS]),
    "judge": (["ttt judge RUBRIC CANDIDATE"],
              "Grade CANDIDATE against each item of RUBRIC." + FAST, [SMART, MAXTOKENS, CUTOFF, AS]),
    "decide": (['ttt decide QUESTION --option A --option B'],
               "The device picks one option and scores all of them. Exit code 0: a valid "
               "record. 1: device error. 2: bad reply or bad arguments." + FAST, [
                   ("--option TEXT", "One choice. Give 2 to 10."),
                   ("--criteria TEXT", "Something to judge by. Repeat as needed."),
                   JSON,
                   ("--response FILE", "Parse a saved reply (- for stdin) and do not call "
                                       "the device."),
                   ("--route NAME", "Ask this model, not the loaded one. Needed with "
                                    "TTT_VIA_WOOLLAMA=1."),
                   SMART, MAXTOKENS, CUTOFF, AS]),
    "classify": (["ttt classify QUESTION [TEXT...]"],
                 "Ask a decision model (d3) about TEXT. With no --option or --level the "
                 "answer is yes or no. For one TEXT the first line is the answer; the rest "
                 "are probabilities. For more than one, each line is the answer, a tab, "
                 "and the item; the model loads once. TEXT can be - for stdin. "
                 "Loads d3-lite if no d3 model is loaded." + STAYS, [
                     ("--text TEXT", "One item. Give it again for more."),
                     ("--file FILE", "The whole file is one item. Give it again for more. "
                                     "Its line shows the path."),
                     ("--batch FILE", "Each line of FILE that is not empty is an item. "
                                      "FILE can be - for stdin."),
                     ("--batch-format NAME", "lines (default), jsonl (each line a JSON string, "
                                             "or an object with a text field) or yaml (a line "
                                             "that is --- parts the items; an item can be "
                                             "many lines, and its text is not parsed)."),
                     ("--option LABEL[=MEANING]", "Pick one. Give two or more."),
                     ("--level TEXT", "Score on a scale. Give 2 to 10, lowest first."),
                     MODEL, JSON, RESTORE]),
    "fits": (["ttt fits NAME"],
             "Would NAME load beside the loaded models? Names what the device would "
             "unload. Changes nothing. Exit code 0: it fits, or is loaded. 1: it does "
             "not fit.", [JSON]),
    "disk": (["ttt disk"], "Free space, and the size of each model on the device.", [JSON]),
    "usage": (["ttt usage"],
              "Requests and tokens per model over the last 7 days, as the device "
              "counts them.", [JSON]),
    "changes": (["ttt changes"],
                "Which models were loaded, dropped, downloaded or deleted, by whom, and why. "
                "Reads changes.jsonl in the folder that TTT_CHANGES_DIR names; a watcher "
                "outside ttt writes that file. -C NAME shows one device. A ? after a name "
                "means: this fits the time, but nobody claimed the change. Exit code 3: "
                "there is no log.", [
                    ("-n N", "Show the last N changes, not the last 20."), JSON]),
    "apps": (["ttt apps"],
             "The apps installed on the device, whether each runs, and its port. "
             "Starts and stops nothing.", [JSON]),
    "rerank": (["ttt rerank QUERY CANDIDATE..."],
               "Order the candidates by relevance to QUERY. Uses the device's reranker if "
               "one is installed, else a prompt to the chat model; stderr says which."
               + STAYS + FAST, [
                   ("--file FILE", "Read the candidates from FILE, one per line. Give it "
                                   "again for more."),
                   ("--batch FILE", "The same as --file."),
                   MODEL, RESTORE]),
    "duckeye": (["ttt duckeye REQUEST"],
                "The device writes a duckeye command for your request, and ttt runs it "
                "without a shell. Needs duckeye." + FAST, [
                    ("--path DIR", "Look in DIR."),
                    ("--dry-run", "Show the command; do not run it."),
                    ("--answer", "Answer from the command's output."),
                    ("--allow-where", "Let the command filter rows.")]),
    "do": (["ttt do TEXT"],
           'A read-only file task, run by lackpy in a sandbox: it can read files and cannot '
           'write them. Phrase it as "return X". When no template or rule fits, the model on '
           'your device writes the program (-C picks the device), and the request goes to it '
           'over plain HTTP. A woollama or cascade provider in ~/.lackpy/config.toml wins '
           'over it; other kinds (ollama, anthropic) do not. It ignores a .lackpy/ folder '
           'in the directory it reads. Needs lackpy. This command will move to a plugin, so '
           'ttt help no longer lists it.', [
               ("--path DIR", "Work in DIR.")]),
    "image": (["ttt image TEXT"],
              "Make a picture from a description." + STAYS + " Needs the vendor tiiny CLI, which uses the key in its vendor "
              "config file: TIINY_AUTH_KEY does not reach it.", [
        RESTORE,
        ("--transparent", "Transparent background. Needs Pillow."),
        ("--size N|WxH", "The size of the picture that the device renders, in pixels: 1024, or 768x512. "
                         "With none: 512 by 512. The image.size setting gives a default."),
        ("--steps N", "How many sampling steps the device takes. More steps take longer. "
                      "The image.steps setting gives a default."),
        ("--sprite N", "After the render, make a sprite on this computer: the longest side "
                       "becomes N pixels, with 16 colours. Needs Pillow. The older name is --px."),
        MODEL,
        ("--out FILE", "Where to write the picture. A folder gets a file that ttt names. "
         "- writes it to stdout, and then nothing is shown and no path is printed."),
        ("--tmp", "Write the picture to a temporary file only, and print its path. Not with --out."),
        ("--via chafa|jp2a|sixel|open|file", "How to show the picture when it is written. "
         "file shows nothing. With no --via: chafa on a terminal when it is installed, "
         "else file. With --open and no --via: file."),
        ("--open", "Open the picture with the desktop's program for it (xdg-open, or the "
         "program in TTT_OPENER).")]),
    "ocr": (["ttt ocr IMAGE"], "Read the text in a picture. IMAGE can be - for stdin. With the tiiny engine it "
            "makes a model that reads images the loaded chat model; -R does not change it "
            "back.", [
        ("--engine NAME", "tiiny (the device, default) or rapidocr (this computer's CPU; "
                          "needs rapidocr_onnxruntime). --engine-list prints "
                          "the two names, and stops."),
        MODEL, OUT]),
    "embed": (["ttt embed TEXT..."],
              "Text to an embedding vector. With several texts, one JSON line each." + STAYS, [
                  ("--file FILE", "Embed each line of FILE. Give it again for more."),
                  ("--batch FILE", "The same as --file."), MODEL, RESTORE]),
    "say": (["ttt say TEXT"], "Text to speech on the device. Reads stdin when there is no "
                              "argument." + STAYS, [
        ("--voice NAME", "Voice (default F1). --voice-list prints the voices of the "
                         "default model, and stops."),
        ("--lang CODE", "Language (default auto)."),
        MODEL, PLAY, VOLUME, OUT, RESTORE]),
    "asr": (["ttt asr AUDIO"],
            "Speech to text, from any audio or video file that ffmpeg can read. AUDIO can "
            "be - for stdin." + STAYS + " Needs ffmpeg.", [
                ("--timestamps", "Include times."), MODEL, OUT, RESTORE]),
    "listen": (["ttt listen"],
               "Record from the microphone, then turn it to text. Needs a recorder "
               "(parecord, pw-record or arecord) and ffmpeg.", [
                   ("--seconds N", "How long to record (default 8)."), OUT]),
    "music": (["ttt music TEXT"], "Make music from a description." + STAYS, [
        ("--seconds N", "Length (default 10)."),
        ("--full", "A track three times as long, with --seconds of preview."),
        MODEL, PLAY, VOLUME, OUT, RESTORE]),
    "config": (["ttt config", "ttt config add NAME", "ttt config default [NAME]",
                "ttt config remove NAME", "ttt config list", "ttt config keys",
                "ttt config get KEY", "ttt config set KEY VALUE", "ttt config unset KEY",
                "ttt config dir [--all]"],
               "The devices this computer knows, and which one ttt uses by default. Alone, "
               "it lists them. add names the device tiiny is logged in to now; do it once "
               "for each device, then pick one with -C NAME. default sets the one to use "
               "without -C, or prints it. remove forgets a name. list prints the settings "
               "that are set, each with its source; keys prints every setting. get prints "
               "one value (exit 1 if it has none). set and unset change the ttt config "
               "file; with -C NAME or --device NAME they change the setting of that "
               "device only. dir prints the folder of the config file, even if it does not exist "
               "yet. None of these contacts a device.", [
                   ("--from FILE", "With add: name the device in this vendor config file."),
                   ("--force", "With add: replace a name that exists."),
                   ("--none", "With default: go back to the device tiiny is logged in to."),
                   ("--all", "With dir: label every place ttt keeps files: config, devices, models, state.")]),
    "status": (["ttt status"], "Device health. " + VENDOR, [JSON]),
    "top": (["ttt top"], "NPU use and loaded models. " + VENDOR, [JSON]),
    "models": (["ttt models"], "The models loaded now. " + VENDOR, [
        ("--all", "Every model downloaded to the device."),
        ("--aliases", "What each role name means on this device."), JSON]),
    "load": (["ttt load NAME"],
             "Load a model. NAME is a model ID or a role: fast smart coder embed rerank "
             "ocr image tts asr music classify. A role means the best such model on the device "
             "(see ttt models --aliases). The part of an ID after the / works too, if only "
             "one model has it. Set your own aliases in ttt/models, in your "
             "config directory. " + VENDOR, [JSON]),
    "unload": (["ttt unload NAME"], "Unload a model. NAME is a model ID, an alias, or the part of an ID "
               "after the / if only one model has it. "
               + VENDOR, [("--all", "Unload every model."), JSON]),
    "state": (["ttt state", "ttt state save", "ttt state load [FILE]"],
              "The set of loaded models. Alone, it prints their IDs. save writes them to "
              "a file for this device; load stops every model that is not in the file and "
              "loads every model that is. FILE can be - for stdin. Exit code 3: no saved "
              "file, or a listed model is not installed (nothing is stopped then).", [
                  ("--out FILE", "With save: write to FILE (- for stdout).")]),
    "unlock": (["ttt unlock"],
               "Unlock the device's storage after a reboot. Until then, requests fail "
               "with HTTP 502.", []),
    "completion": (["ttt completion bash"],
                   "Print a completion script for bash: Tab then completes commands, flags, "
                   "unit names, roles, voices and files. It reads local files only, so it "
                   "does not wait on the device. Turn it on in a shell, or in your bashrc, "
                   "with:  source <(ttt completion bash)", []),
    "tutorial": (["ttt tutorial [next|prev|explain|restart|N]", "ttt tutorial --mock", "ttt tn"],
                 "A guided walk through docs/tutorial.md, one step at a time. It shows each "
                 "step and keeps your place; you run the commands in your own shell. It "
                 "does not check what you ran. Needs no unit and no key.", [
                     ("next", "Show the next step. ttt tn does the same."),
                     ("prev", "Show the step before."),
                     ("explain", "What the step's commands do, with sample output."),
                     ("restart", "Go back to step 1."),
                     ("N", "Show step N."),
                     ("--mock", "Start the mock device in a shell, with the tutorial in it. "
                                "In the git checkout only.")]),
    "update": (["ttt update [--check] [-v]"],
               "Bring this git checkout up to origin/main, by fast-forward only. It prints "
               "the old and new commit and the new subjects. It refuses, with exit 1, if "
               "tracked files changed, the branch has commits main lacks, there is no origin "
               "or no branch, or the fetch fails. Untracked files are never touched. On a "
               "package install it prints how to update the package. Needs no unit and no key. "
               "Exit codes: 0 done or current, 1 refused, 5 behind (--check).", [
                   ("--check", "Fetch and report. Change nothing. Exit 5 if behind."),
                   ("-v", "Show git's own text when the fetch fails.")]),
    "install": (["ttt install [--dir DIR] [--force]"],
                "Make ~/.local/bin/ttt a link to this checkout's bin/ttt. It says if the "
                "folder is not in your PATH. It does not use sudo, the network or your "
                "shell profile. Needs no unit and no key.", [
                    ("--dir DIR", "Link in DIR, which must exist."),
                    ("--force", "Replace a file or link that is there. Not a folder.")]),
    "doctor": (["ttt doctor"],
               "Check the whole path to the device, and that a chat model is loaded. Says "
               "what is wrong. The first lines name the account (from the vendor CLI), the "
               "unit and how it was picked, the hardware, and where the key came from.", []),
    "logs": (["ttt logs [TEXT]"],
             "Search the device's own service log, for the cause behind a 500 or 502. "
             "Needs a direct route to the device.", [
                 ("--errors", "Errors only."),
                 ("-n N", "How many lines."),
                 ("--session ID", "An older log session.")]),
    "api": (["ttt api PATH"],
            "Call the device's management API with your key. PATH is under /api/v1, "
            "for example /models/storage.", [("--post JSON", "POST this body.")]),
    "tiiny": (["ttt tiiny ARGS..."],
              "Run the vendor tiiny CLI. With -C or TTT_DEVICE, it gets that device's "
              "--config. For its own help: ttt tiiny help", []),
}

COMMON = ("Any command takes -C NAME|FILE (or --device NAME) to pick the device, "
          "-q to hide progress lines, and -v to show each request. "
          "-m, -T, --think and --max-tokens may stand before the command or behind it. "
          "Exit codes: 0 ok, 1 failed, 2 bad usage, 3 something is missing.")


# Short examples under a command's flags. Keep each line short: it must fit a phone.
for _c in ("ocr", "asr", "listen", "duckeye"):
    HELP[_c][2].append(AS)

EXAMPLES = {
    "ask": ['ttt ask "why is the sky blue?"',
            'echo "2+2?" | ttt ask -',
            'ttt ask --think "plan a trip"'],
}


def flag_table():
    """The rows of flags.tsv: ([flag rows], {word: family}). A row is a dict of its six fields."""
    rows, words = [], {}
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "flags.tsv")) as f:
        for line in f:
            if not line.strip() or line.startswith("#") or line.startswith("family\t"):
                continue
            fam, letter, long_, value, verbs, text = line.rstrip("\n").split("\t", 5)
            if letter == "=":
                words[long_] = fam
            else:
                rows.append(dict(family=fam, letter=letter, long=long_, value=value, verbs=verbs, help=text))
    return rows, words


def family_letters(cmd):
    """The lines of the short flags of the family that `cmd` is in, from flags.tsv."""
    rows, words = flag_table()
    fam = words.get(cmd, "task")
    out = []
    for r in rows:
        verbs = r["verbs"].split(",")
        if r["family"] in (fam, "global") and r["letter"] != "-" and (r["family"] == "global" or "*" in verbs or cmd in verbs):
            val = "" if r["value"] == "-" else " " + r["value"]
            out.append(("%s, %s%s" % (r["letter"], r["long"].split("|")[0], val), r["help"]))
    return fam, out


def render(cmd, width):
    usage, text, flags = HELP[cmd]
    width = max(width, 20)

    def wrap(s, indent=""):
        return textwrap.wrap(s, width, initial_indent=indent, subsequent_indent=indent,
                             break_on_hyphens=False)

    out = []
    for line in usage:
        out += textwrap.wrap(line, width, subsequent_indent="    ", break_on_hyphens=False)
    out += wrap(text, "  ")
    for flag, desc in flags:
        out += [""] + wrap(flag) + wrap(desc, "  ")
    fam, letters = family_letters(cmd)
    out += ["", "Short flags (%s family)" % fam]
    for flag, desc in letters:
        out += wrap(flag, "  ") + wrap(desc, "    ")
    if cmd in EXAMPLES:
        out += ["", "Examples"] + ["  " + ex for ex in EXAMPLES[cmd]]
    out += [""] + wrap(COMMON)
    return "\n".join(out)


for _c in ("ask", "code", "review", "judge", "decide", "say", "music", "image"):
    HELP[_c][2].insert(0, TEMPLATE)
for _c in ("embed", "rerank"):
    HELP[_c][2].insert(0, TEMPLATE_EACH)
# The input set: the same flags, and the same words, on each command that takes a text.
for _c, _how in (("ask", EACH), ("prompt", EACH), ("code", EACH), ("review", EACH), ("options", EACH),
                 ("image", MEDIA), ("say", MEDIA), ("music", MEDIA), ("dialog", JOINED), ("do", JOINED),
                 ("chat", JOINED)):
    _u, _t, _f = HELP[_c]
    if _how is EACH:
        _how += ONE_REFUSED
    if _c == "prompt":
        _how += " With --dialog they are one text, as in ttt dialog."
    if _c == "options":
        _how += " With --pick they are one text, with a blank line between them."
    _f += [IN_TEXT, IN_FILE, IN_BATCH, IN_FORMAT]
    if _how is not JOINED and _c not in ("dialog", "do", "chat"):
        if not any(f == "--json" for f, _ in _f):
            _f.append(RECORDS)
        _f.append(YAML)
    HELP[_c] = (_u, _t + _how, _f)
for _c in ("ask", "prompt", "dialog", "options", "judge", "decide", "code", "review", "chat"):
    if CHATMODEL not in HELP[_c][2]:
        HELP[_c][2].append(CHATMODEL)
    HELP[_c][2].append(AGENT)
    HELP[_c][2].append(MCP)
    HELP[_c][2].append(MAXSTEPS)


def config_names(kind, ext):
    """The names in one folder of the ttt config directory: KIND/NAME.EXT."""
    d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                     "ttt", kind)
    try:
        return sorted(f[:-len(ext)] for f in os.listdir(d) if f.endswith(ext) and not f.startswith("."))
    except OSError:
        return []


def template_names():
    """The names that -T takes: templates/NAME.md in the ttt config directory."""
    return config_names("templates", ".md")


# --- completion ----------------------------------------------------------------
# The flags come from HELP, so help and completion cannot disagree.

GLOBAL = ["-C", "--config", "--device", "-R", "--restore", "--keep", "--why", "-q", "--quiet",
          "-v", "--verbose", "--version"]
PICKS = {"--engine": ["tiiny", "rapidocr"], "--batch-format": ["lines", "jsonl", "yaml"]}
LISTS = {"--model": "--model-list", "--voice": "--voice-list", "--engine": "--engine-list",
         "--agent": "--agent-list"}
FILES, DIRS = "__files__", "__dirs__"   # for the shell to fill in
PLAIN = re.compile(r"[A-Za-z0-9._:/@+=-]+")

SCRIPT = r'''# bash completion for ttt. Turn it on with:  source <(ttt completion bash)
_ttt() {
  local cur="${COMP_WORDS[COMP_CWORD]}" out w files=0 dirs=0
  local -a words=()
  out="$(ttt __complete "${COMP_WORDS[@]:1:COMP_CWORD}" 2>/dev/null)" || return 0
  while IFS= read -r w; do
    case "$w" in
      __files__) files=1;;
      __dirs__) dirs=1;;
      "") ;;
      *) words+=("$w");;
    esac
  done <<<"$out"
  # The candidates are data: unit names and aliases come from files. They are
  # matched as plain text. `compgen -W` would expand them as shell words, and so
  # run a name like $(…).
  COMPREPLY=()
  for w in ${words[@]+"${words[@]}"}; do
    [[ "$w" == "$cur"* ]] && COMPREPLY+=("$w")
  done
  if [ "$files" = 1 ]; then mapfile -t -O "${#COMPREPLY[@]}" COMPREPLY < <(compgen -f -- "$cur"); fi
  if [ "$dirs" = 1 ]; then mapfile -t -O "${#COMPREPLY[@]}" COMPREPLY < <(compgen -d -- "$cur"); fi
  if [ "$files$dirs" != 00 ]; then compopt -o filenames 2>/dev/null || true; fi
}
complete -F _ttt ttt
'''


def flags_of(cmd):
    """{flag: the word for its value, or ""} for one command, list flags included."""
    out = {}
    for flag, _ in HELP[cmd][2]:
        spellings = flag.split(", ")
        value = spellings[-1].partition(" ")[2].strip("[]")
        for sp in spellings:
            out[sp.split()[0]] = value
    for flag, lister in LISTS.items():
        if flag in out:
            out[lister] = ""
    return out


def lib():
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import tiinylib
    return tiinylib


CHAT_VERBS = ["new", "list", "save", "rename", "delete", "clear", "rewind", "edit", "unset"]
CHAT_KEYS = ["agent", "model", "smart", "mcp", "max-steps", "config", "device", "all"]


def chat_threads():
    """The threads of this terminal, by number and by full name. It reads the
    store and changes nothing: no wipe, and no store is made."""
    lib()
    import tiinythread as th
    root = th.peek()
    if not root:
        return None
    scope = th.scope_now(os.environ)
    out = []
    for row in th.listing(root, scope):
        if "/" in row["name"]:
            continue
        head, _, number = row["name"].rpartition("-")
        if head == scope["name"] and number.isdigit():
            out.append(number)
        out.append(row["name"])
    return out


def complete_chat(before, cur, flags):
    prev = before[-1] if before else ""
    if prev in ("-t", "--thread"):
        names = chat_threads()
        return [] if names is None else names + ["+", "-"]
    rest, skip = [], False
    for w in before[before.index("chat") + 1:]:
        if skip:
            skip = False
        elif w.startswith("-"):
            skip = bool(flags.get(w)) and "=" not in w
        else:
            rest.append(w)
    if cur.startswith("-") or flags.get(prev):
        return None
    if not rest:
        return CHAT_VERBS
    if rest[0] in ("save", "delete", "clear", "edit", "rename") and len(rest) == 1:
        return chat_threads() or []
    if rest[0] == "unset":
        return CHAT_KEYS
    return []


def complete(words):
    """Candidates for the last of `words`, the one being typed. Local files only."""
    cur, before = (words[-1], words[:-1]) if words else ("", [])
    cmd, skip = None, False
    rows, _ = flag_table()
    takes = {sp for r in rows if r["value"] != "-" and "+front" in r["verbs"].split(",")
             for sp in [r["letter"]] + r["long"].split("|") if sp != "-"}
    for w in before:
        if skip:
            skip = False
        elif w in takes:
            skip = True                     # the value of a flag before the command is not the command
        elif not w.startswith("-"):
            cmd = w
            break
    prev = before[-1] if before else ""
    if cmd == "config":
        rest = [w for w in before[before.index("config") + 1:] if not w.startswith("-")]
        if not rest:
            return ["add", "default", "remove", "list", "keys", "get", "set", "unset", "dir"]
        if rest[0] == "dir":
            return ["--all"]
        if rest[0] in ("get", "set", "unset") and len(rest) == 1:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config-keys.tsv")) as f:
                return [ln.split("\t")[0] for ln in f if ln.strip() and not ln.startswith("#")]
    if cmd == "update":
        return ["--check", "-v"]
    if cmd == "install":
        return ["--dir", "--force"]
    if cmd == "tutorial":
        return ["next", "prev", "explain", "restart", "--mock"]
    if prev == "--device":
        return lib().known_devices()
    if prev in ("-C", "--config"):
        return lib().known_devices() + [FILES]
    flags = flags_of(cmd) if cmd in HELP else {}
    if cmd == "chat":
        found = complete_chat(before, cur, flags)
        if found is not None:
            return found
    if flags.get(prev):
        if prev in ("-T", "--template"):
            return template_names() + [FILES]
        if prev in ("-A", "--agent"):
            return [ln.split("\t")[0] for ln in lib().names().agent_list()] + [FILES]
        if prev in ("-M", "--mcp"):
            return config_names("mcp", ".json") + [FILES]
        if prev == "--voice":
            return list(lib().VOICES)
        if prev == "--model":
            t = lib()
            return list(t.LISTED_ROLES) + t.user_aliases()
        if prev in PICKS:
            return PICKS[prev]
        if "|" in flags[prev]:              # the help spells the values out: plain|rich
            return flags[prev].split("|")
        word = flags[prev].split()[0]
        return [FILES] if word in ("FILE", "IMAGE", "AUDIO") else [DIRS] if word == "DIR" else []
    if cur.startswith("-"):
        return list(flags) + GLOBAL
    if cmd is None:
        return sorted(c for c in HELP if c != "do")    # it will move to a plugin
    if cmd in HELP and any(w in u.split() for u in HELP[cmd][0] for w in ("FILE", "IMAGE", "AUDIO")):
        return [FILES]
    return []


if __name__ == "__main__":
    if sys.argv[1:2] == ["--complete"]:
        try:
            # A name that is not a plain word is not offered: a shell reads the list.
            found = [w for w in complete(sys.argv[2:]) if PLAIN.fullmatch(w)]
            if found:
                print("\n".join(found))
        except Exception:  # a Tab press never prints a trace
            pass
        sys.exit(0)
    if sys.argv[1:2] == ["--completion"]:
        shell = sys.argv[2] if len(sys.argv) > 2 else ""
        if shell in ("-h", "--help"):
            print(render("completion", shutil.get_terminal_size((80, 24)).columns))
            sys.exit(0)
        if shell != "bash":
            print("ttt completion: there is a script for bash only (ttt completion bash)",
                  file=sys.stderr)
            sys.exit(2)
        print(SCRIPT, end="")
        sys.exit(0)
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in HELP:
        print("ttt: unknown command: %s (see ttt --help)" % name, file=sys.stderr)
        sys.exit(2)
    print(render(name, shutil.get_terminal_size((80, 24)).columns))
