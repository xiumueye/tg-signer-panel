# TG Signer Panel

[简体中文](./README.md)

This fork builds on Amchii’s `tg-signer` with a mobile layout, multiple Telegram accounts per task, a shared scheduler, run history, and subscription proxy management. The web panel, Mihomo proxy, and task scheduler run in one Docker container named `tg-signer`. Upstream attribution appears at the end of this document.

## Deploy one container

Install Git, Docker Engine, and Docker Compose v2 on the host, then run the following commands in a Linux terminal.

```sh
git clone https://github.com/xiumueye/tg-signer-panel.git
cd tg-signer-panel
docker volume create docker_signer-data
docker volume create docker_mihomo-data
docker volume create docker_signer-logs
sh docker/deploy.sh start
cat docker/.env
```

The first start builds the image and saves a generated access code in `docker/.env`. Open `http://127.0.0.1:8080`. To access a remote host, edit `docker/.env`, set `TG_SIGNER_BIND_HOST=0.0.0.0` and your chosen `TG_SIGNER_WEB_PORT`, then run `sh docker/deploy.sh start` again. Sign in with the access code and change the panel password under Settings.

Import a subscription and apply a proxy node, sign in to Telegram, then create a check-in task. The scheduler starts with the container and currently uses `Asia/Shanghai`. The deployment guide covers setup, task fields, updates, backups, restores, and migration from the earlier multi-container deployment.

[Deployment guide in Chinese](./docs/deployment.md) · [Docker commands and upstream deployment](./docker/README.md)

### Features

- Daily scheduled check-ins with random time deviation
- All check-in tasks share account scope, daily/cron/interval schedules, pause/resume, and run history through the scheduler inside the container
- Click keyboard buttons based on configured text
- Use AI for image recognition and click the matching keyboard button
- Monitor personal, group, and channel messages, then forward or auto-reply
- Execute action flows based on configuration

  **...**

### Upstream CLI installation

Requires Python 3.10 or above.

```sh
pip install -U tg-signer
```

Or install the performance extras:

```sh
pip install "tg-signer[speedup]"
```

#### WebUI

`tg-signer` also ships with a WebUI. Install it with:

```sh
pip install "tg-signer[gui]"
```

![webgui](./assets/webui.jpeg)

### Docker

#### GitHub Container Registry

Amchii’s upstream publishes two prebuilt images on GitHub Container Registry.
`ghcr.io/amchii/tg-signer:<tag>` (CLI) and
`ghcr.io/amchii/tg-signer:<tag>-webui` (CLI + WebUI).
Build this fork’s enhanced panel from source using the single-container steps above.

#### Local

If you want to build the image yourself, the local build flow is still available.
See the Dockerfiles in the [docker](./docker) directory and its
[README](./docker/README.md).

### Usage

```text
Usage: tg-signer [OPTIONS] COMMAND [ARGS]...

  Use <subcommand> --help for usage instructions

Subcommand aliases:
  run_once -> run-once
  send_text -> send-text

Options:
  -l, --log-level [debug|info|warn|error]
                                  Log level: `debug`, `info`, `warn`, `error`
                                  [default: info]
  --log-file PATH                 Log file path, can be relative  [default: logs/tg-
                                  signer.log]
  --log-dir PATH                  Log directory, can be relative  [default: logs]
  -p, --proxy TEXT                Proxy address, for example:
                                  socks5://127.0.0.1:1080. Overrides the
                                  `TG_PROXY` environment variable  [env var:
                                  TG_PROXY]
  --session_dir PATH              Directory used to store TG sessions, can be
                                  relative  [default: .]
  -a, --account TEXT              Custom account name. The session file will be
                                  named <account>.session  [env var: TG_ACCOUNT;
                                  default: my_account]
  -w, --workdir PATH              tg-signer working directory, used to store
                                  configs and check-in records  [default: .signer]
  --session-string TEXT           Telegram Session String. Overrides the
                                  `TG_SESSION_STRING` environment variable
                                  [env var: TG_SESSION_STRING]
  --in-memory                     Store the session in memory instead of a file
  --help                          Show this message and exit.

Commands:
  export                  Export configuration, defaults to stdout
  import                  Import configuration, defaults to stdin
  list                    List existing configurations
  list-members            List chat members (groups or channels; channels require
                          admin permissions)
  list-folders            List regular Telegram chat folders
  list-sign-records       List the latest N check-in records
  list-topics             List group topic IDs (`message_thread_id`)
  list-schedule-messages  Show configured scheduled messages
  llm-config              Configure the LLM API
  login                   Log in to an account (used to obtain a session)
  migrate-sign-records    Migrate check-in records from JSON to SQLite (keeps the
                          original files by default)
  logout                  Log out and delete the session file
  monitor                 Configure and run monitoring
  multi-run               Run multiple accounts with a shared configuration
  reconfig                Reconfigure
  run                     Run check-in tasks based on task configuration
  run-once                Run a check-in task once, even if it has already run
                          today
  schedule-messages       Batch configure Telegram's built-in scheduled messages
  send-dice               Send one DICE message. Make sure the current session has
                          already "seen" this `chat_id`
  send-text               Send one text message. Make sure the current session has
                          already "seen" this `chat_id`
  version                 Show version
  webgui                  Start the WebGUI (requires
                          `pip install "tg-signer[gui]"`)
```

Examples:

```sh
tg-signer run
tg-signer run my_sign  # Run the 'my_sign' task directly, without prompting
tg-signer run-once my_sign  # Run the 'my_sign' task once directly
tg-signer list-folders  # List regular Telegram folders and their explicit chat counts
tg-signer login --from-folder Sign  # Log in and discover chats from the Sign folder
tg-signer run --from-folder Sign my_sign  # Discover chats from Sign before running the task
tg-signer list-sign-records linuxdo -n 5  # View the latest 5 check-in records for task linuxdo
tg-signer migrate-sign-records  # Migrate check-in records under .signer/signs to SQLite
tg-signer send-text 8671234001 /test  # Send '/test' to chat_id '8671234001'
tg-signer send-text @neo /test  # Send '/test' to username '@neo'
tg-signer send-text --message-thread-id 1 -- -1003763902761 checkin  # Send to a group topic (message_thread_id=1)
tg-signer send-text -- -10006758812 water  # For negative numbers, use POSIX style and add '--' before '-'
tg-signer send-text --delete-after 1 8671234001 /test  # Send '/test' to chat_id '8671234001' and delete it after 1 second
tg-signer list-members --chat_id -1001680975844 --admin  # List channel admins
tg-signer list-topics --chat_id -1003763902761 --limit 50  # List group topics and message_thread_id
tg-signer schedule-messages --crontab '0 0 * * *' --next-times 10 -- -1001680975844 hello  # Send a message to '-1001680975844' at 00:00 for the next 10 days
tg-signer schedule-messages --crontab '0 0 * * *' --next-times 3 --message-thread-id 1 -- -1003763902761 hello  # Configure scheduled messages for a group topic
tg-signer monitor run  # Configure and run personal/group/channel message monitoring and auto reply
tg-signer multi-run -a account_a -a account_b same_task  # Run 'account_a' and 'account_b' using the same 'same_task' config
tg-signer webgui --auth-code averycomplexcode  # Start the WebGUI
```

### Configure a Proxy (Optional)

`tg-signer` does not read the system proxy. Use the `TG_PROXY` environment
variable or the `--proxy` argument instead.

If the port is omitted, SOCKS4/5 defaults to `1080` and HTTP defaults to `8080`.

For example:

```sh
export TG_PROXY=socks5://127.0.0.1:7890
```

#### Import a subscription and select a node

This copy adds a subscription and proxy tab to the WebUI. Import a URL, choose a node, and apply it. Update, refresh, latency testing, and disabling are supported. A dedicated Mihomo instance parses Clash YAML, URI lists, and Base64 subscriptions; node protocols are not passed directly to Telegram as SOCKS proxies.

The included Compose setup runs the WebUI, Mihomo, and the check-in scheduler in one `tg-signer` container. For a fresh deployment, create the three data volumes described in the Docker guide before starting it.

```sh
sh docker/deploy.sh start
cat docker/.env
```

The script creates and preserves a random panel access code in `docker/.env`. Open localhost port 8080 and enter that code. For server access, set `TG_SIGNER_BIND_HOST=0.0.0.0` in that file and redeploy. Controller and SOCKS ports remain private to the Docker network. Settings, tasks, and sessions persist in `signer-data`; Mihomo selections persist in `mihomo-data`; shared logs persist in `signer-logs`. Keep these volumes private. Use a dedicated core: importing replaces its configuration.

For a native installation, run `python -m tg_signer.proxy --workdir .signer`, start Mihomo with `.signer/mihomo/config.yaml`, then run `tg-signer --workdir .signer webgui`. Controller and SOCKS defaults are ports 9090 and 7893. Advanced settings must match the running core.

New workers in the same workdir read the saved proxy, with precedence `--proxy` > `TG_PROXY` > saved selection. Restart running workers after changing settings; node changes affect new connections. Disabling stops workers using the saved proxy but leaves the core running.

Open the account login tab, enter your phone number with its country prefix, and request a code. Submit the received code, then your two-step verification password if required. The default account name is `my_account`; sessions and user details are saved in the current workdir. Tasks must use the same `--workdir`, `--session_dir`, and account name. Login uses the configured proxy; an optional temporary SOCKS/HTTP proxy URL is available under login settings. Codes and passwords are not saved in browser storage. Cancellation or five minutes of inactivity releases the login connection. The panel auth code and Telegram authorization are separate.

This Compose setup seeds the saved button task for `@chatuserfl_bot`. It clicks the check-in button every `3600 + random 60–120` seconds without sending `/start` repeatedly. Open the bot once in Telegram so its button exists in the chat history. The scheduler starts with the container. The `hourly` command remains an alias for starting the complete container.

```sh
sh docker/deploy.sh hourly
# Later, replace source files in the same directory and preserve docker/.env:
sh docker/deploy.sh update
```

The scheduler inside the container scans every check-in task under `signs/`, runs each task with its saved account scope and schedule, and preserves per-account next-run times and history. A new daily or cron task waits for its next scheduled time when it has no history. A new interval task runs immediately. Tasks support daily time, custom cron, and elapsed intervals with random delay. The default account is `my_account`. Set `TG_ACCOUNT` in `docker/.env` to match any custom login name. The server maintains Telegram access and the phone can stay offline. Build this source to get the local UI changes. Upstream prebuilt images do not contain them. Deployment, stopping, logs, and updates are covered in the [Docker guide](./docker/README.md).

The green run button on any check-in task runs due or new accounts and retries failed accounts. Accounts still waiting retain their results and scheduled times. The unified scheduler accepts the request within five seconds. The WebUI starts it when needed. Duplicate clicks during execution are coalesced. Each account that actually runs schedules its next attempt from completion and the active scheduling rule. Connection errors and timeouts remain visible and schedule the next attempt. The combined container manages the WebUI, proxy, and scheduler together.

Every task provides run, pause, resume, edit, and delete controls in the action column and beside the mobile task title. Pausing lets the current account finish, prevents later accounts from starting, and cancels pending manual requests. Account results and scheduled times are retained. The pause state is saved in the data directory and survives container restarts and updates. Resuming follows each account's original schedule and runs only due accounts; manual runs are blocked while paused.

### Login

```sh
tg-signer login
```

Follow the prompts to enter your phone number and verification code. The command
will print your recent chats, so make sure the chat you want to use for
check-ins is included.

Signer `chat_id` also supports integer IDs and `@`-prefixed usernames such as
`@neo`.

For forum-style groups, the login output also prints each topic's
`message_thread_id`, which can be used directly with `--message-thread-id`.

If a target chat is not in the recent list, create a regular Telegram folder and
manually add the target chats. You can then load it by name or ID:

```sh
tg-signer list-folders
tg-signer login --from-folder Sign
# Use the ID when multiple folders have the same name
tg-signer login --from-folder 2
```

`--from-folder` discovers chats from the folder and is also available on `run`,
`run-once`, `multi-run`, `automation run`, and `monitor run`. When specified,
all manually included or pinned chats in the folder are loaded and
`--num-of-dialogs` is ignored. Folders whose membership is generated from
dynamic rules such as contacts, bots, groups, or channels are not supported;
use a regular folder containing only manually added chats.

### Time Zone

Scheduling-related commands such as `run` and `schedule-messages` resolve the
time zone in the following order:

1. the `TZ` environment variable
2. the local time zone recognized by Python
3. `Asia/Shanghai` as the final fallback

If you need schedules to follow a specific time zone, set `TZ` before starting
the process.

### Get Group Topic IDs

```sh
tg-signer list-topics --chat_id -1003763902761
```

This prints the visible topics in the forum group, including each
`message_thread_id`, title, and status, which makes topic-based configuration
much easier.

### Send a Message Once

```sh
tg-signer send-text 8671234001 hello  # Send 'hello' to chat_id '8671234001'
tg-signer send-text @neo hello  # Send 'hello' to username '@neo'
```

### Run a Check-in Task

```sh
tg-signer run
```

Or specify the task name in advance:

```sh
tg-signer run linuxdo
```

Then follow the prompts to configure it.

#### Example

```text
Start configuring task <linuxdo>
Check-in 1
1. Chat ID (from recent chats during login or @username): 7661096533
2. Chat name (optional): jerry bot
3. Send to a topic (`message_thread_id`)? (y/N): y
4. message_thread_id: 1
5. Start configuring <actions>. Please configure them in the real check-in order.
  1: Send plain text
  2: Send a Dice emoji
  3: Click a keyboard button based on text
  4: Select an option based on an image
  5: Reply to a math question

Action 1:
1. Enter the number of the action: 1
2. Enter the text to send: checkin
3. Continue adding actions? (y/N): y
Action 2:
1. Enter the number of the action: 3
2. Enter the keyboard button text to click: Check in
3. Continue adding actions? (y/N): y
Action 3:
1. Enter the number of the action: 4
Image recognition uses the configured LLM. Make sure your model supports image input.
2. Continue adding actions? (y/N): y
Action 4:
1. Enter the number of the action: 5
Math questions are answered by the configured LLM.
2. Continue adding actions? (y/N): y
Action 5:
1. Enter the number of the action: 2
2. Enter the dice emoji to send (for example 🎲, 🎯): 🎲
3. Continue adding actions? (y/N): n
Before running, set `OPENAI_API_KEY` and `OPENAI_BASE_URL` correctly via environment variables.
The default model is "gpt-4o", and can be changed with `OPENAI_MODEL`.
6. Delete the check-in message after N seconds (wait N seconds after sending before deleting; enter '0' for immediate deletion, or press Enter to keep it), N: 10
╔════════════════════════════════════════════════╗
║ Chat ID: 7661096533                            ║
║ Name: jerry bot                                ║
║ Message Thread ID: 1                           ║
║ Delete After: 10                               ║
╟────────────────────────────────────────────────╢
║ Actions Flow:                                  ║
║ 1. [Send plain text] Text: checkin             ║
║ 2. [Click by text] Click: Check in             ║
║ 3. [Select by image]                           ║
║ 4. [Reply to math question]                    ║
║ 5. [Send Dice emoji] Dice: 🎲                  ║
╚════════════════════════════════════════════════╝
Check-in 1 configured successfully

Continue configuring check-ins? (y/N): n
Daily check-in time (time or crontab expression, such as '06:00:00' or '0 6 * * *'):
Random time deviation in seconds (default is 0): 300
```

### Configure and Run Monitoring

```sh
tg-signer monitor run my_monitor
```

Then follow the prompts.

#### Example

```text
Start configuring task <my_monitor>
Both chat IDs and user IDs support either integer IDs or string usernames. Usernames must start with @, such as @neo.

Configure monitor item 1
1. Chat ID (the ID shown in the recent chats output during login): -4573702599
2. Match rule ('exact', 'contains', 'regex', 'all'): contains
3. Rule value (required): kfc
4. Only match messages from specific user IDs (comma-separated; press Enter to match all): @neo
5. Default text to send: V Me 50
6. Regex used to extract the text to send from the message:
7. Delete the sent message after N seconds (wait N seconds after sending before deleting; enter '0' for immediate deletion, or press Enter to keep it), N:
Continue configuring? (y/N): y

Configure monitor item 2
1. Chat ID (the ID shown in the recent chats output during login): -4573702599
2. Match rule ('exact', 'contains', 'regex'): regex
3. Rule value (required): Participation keyword: 「.*?」
4. Only match messages from specific user IDs (comma-separated; press Enter to match all): 61244351
5. Default text to send:
6. Regex used to extract the text to send from the message: Participation keyword: 「(?P<keyword>(.*?))」\n
7. Text template to send (supports {extracted}/{group1}/named groups; press Enter if not needed): Join {keyword}
8. Delete the sent message after N seconds (wait N seconds after sending before deleting; enter '0' for immediate deletion, or press Enter to keep it), N: 5
Continue configuring? (y/N): y

Configure monitor item 3
1. Chat ID (the ID shown in the recent chats output during login): -4573702599
2. Match rule (exact, contains, regex, all): all
3. Only match messages from specific user IDs (comma-separated; press Enter to match all):
4. Always ignore messages sent by yourself (y/N): y
5. Default text to send (press Enter if not needed):
6. Use AI to reply? (y/N): n
7. Regex used to extract the text to send from the message (press Enter if not needed):
8. Push messages through ServerChan? (y/N): n
9. Forward to external endpoints (UDP, HTTP)? (y/N): y
10. Forward to UDP? (y/N): y
11. Enter the UDP server address and port (for example `127.0.0.1:1234`): 127.0.0.1:9999
12. Forward to HTTP? (y/N): y
13. Enter the HTTP endpoint (for example `http://127.0.0.1:1234`): http://127.0.0.1:8000/tg/user1/messages
Continue configuring? (y/N): n
```

#### Explanation

1. Both `chat_id` and `user_id` support integer IDs and string usernames.
   Usernames must start with `@`, so use `@neo` instead of `neo`. Note that a
   username may not exist. In the example above, `chat_id=-4573702599` means the
   rule only applies to that chat.

2. Matching rules are currently all case-insensitive:

   1. `exact` means exact match. The message content must equal the configured
      value.

   2. `contains` means substring matching. For example, if `contains="kfc"`,
      the message `"I like MacDonalds rather than KfC"` still matches.

   3. `regex` means regular expression matching. See
      [Python regular expressions](https://docs.python.org/3/library/re.html).
      A match is triggered as soon as the pattern is found anywhere in the
      message. In the example above, `Participation keyword: 「.*?」` can match
      a message like:

      `A new lottery has been created... Participation keyword: 「I want to join」`

      `Please DM the bot first`

   4. You can restrict matches to messages from specific users only, for
      example, group admins instead of any random participant.

   5. You can configure a default outgoing text, meaning the configured text is
      sent immediately whenever a message matches.

   6. You can extract outgoing text with a regex such as
      `Participation keyword: 「(?P<keyword>.*?)」\n`. Use parentheses `(...)` to
      capture the text you want. That pattern can extract `I want to join` from
      the example in step 3 and send it automatically. If you configure a send
      text template, use `{extracted}` or `{group1}` for the first capture group,
      or a named group such as `{keyword}`. For example, `Join {keyword}` sends
      `Join I want to join`.

3. The `Message` structure looks like this:

```json
{
    "_": "Message",
    "id": 2950,
    "from_user": {
        "_": "User",
        "id": 123456789,
        "is_self": false,
        "is_contact": false,
        "is_mutual_contact": false,
        "is_deleted": false,
        "is_bot": false,
        "is_verified": false,
        "is_restricted": false,
        "is_scam": false,
        "is_fake": false,
        "is_support": false,
        "is_premium": false,
        "is_contact_require_premium": false,
        "is_close_friend": false,
        "is_stories_hidden": false,
        "is_stories_unavailable": true,
        "is_business_bot": false,
        "first_name": "linux",
        "status": "UserStatus.ONLINE",
        "next_offline_date": "2025-05-30 11:52:40",
        "username": "linuxdo",
        "dc_id": 5,
        "phone_number": "*********",
        "photo": {
            "_": "ChatPhoto",
            "small_file_id": "AQADBQADqqcxG6hqrTMAEAIAA6hqrTMABLkwVDcqzBjAAAQeBA",
            "small_photo_unique_id": "AgADqqcxG6hqrTM",
            "big_file_id": "AQADBQADqqcxG6hqrTMAEAMAA6hqrTMABLkwVDcqzBjAAAQeBA",
            "big_photo_unique_id": "AgADqqcxG6hqrTM",
            "has_animation": false,
            "is_personal": false
        },
        "added_to_attachment_menu": false,
        "inline_need_location": false,
        "can_be_edited": false,
        "can_be_added_to_attachment_menu": false,
        "can_join_groups": false,
        "can_read_all_group_messages": false,
        "has_main_web_app": false
    },
    "date": "2025-05-30 11:47:46",
    "chat": {
        "_": "Chat",
        "id": -52737131599,
        "type": "ChatType.GROUP",
        "is_creator": true,
        "is_deactivated": false,
        "is_call_active": false,
        "is_call_not_empty": false,
        "title": "Test Group",
        "has_protected_content": false,
        "members_count": 4,
        "permissions": {
            "_": "ChatPermissions",
            "can_send_messages": true,
            "can_send_media_messages": true,
            "can_send_other_messages": true,
            "can_send_polls": true,
            "can_add_web_page_previews": true,
            "can_change_info": true,
            "can_invite_users": true,
            "can_pin_messages": true,
            "can_manage_topics": true
        }
    },
    "from_offline": false,
    "show_caption_above_media": false,
    "mentioned": false,
    "scheduled": false,
    "from_scheduled": false,
    "edit_hidden": false,
    "has_protected_content": false,
    "text": "test, hello",
    "video_processing_pending": false,
    "outgoing": false
}
```

#### Example Runtime Output

```text
[INFO] [tg-signer] 2024-10-25 12:29:06,516 core.py 458 Starting monitoring...
[INFO] [tg-signer] 2024-10-25 12:29:37,034 core.py 439 Matched monitor item: MatchConfig(chat_id=-4573702599, rule=contains, rule_value=kfc), default_send_text=V me 50, send_text_search_regex=None
[INFO] [tg-signer] 2024-10-25 12:29:37,035 core.py 442 Sending text: V me 50
[INFO] [tg-signer] 2024-10-25 12:30:02,726 core.py 439 Matched monitor item: MatchConfig(chat_id=-4573702599, rule=regex, rule_value=参与关键词：「.*?」), default_send_text=None, send_text_search_regex=参与关键词：「(?P<keyword>(.*?))」\n
[INFO] [tg-signer] 2024-10-25 12:30:02,727 core.py 442 Sending text: 我要抽奖
[INFO] [tg-signer] 2024-10-25 12:30:03,001 core.py 226 Message "我要抽奖" to -4573702599 will be deleted after 5 seconds.
[INFO] [tg-signer] 2024-10-25 12:30:03,001 core.py 229 Waiting...
[INFO] [tg-signer] 2024-10-25 12:30:08,260 core.py 232 Message "我要抽奖" to -4573702599 deleted!
```

### Changelog

The changelog has moved to [CHANGELOG.md](CHANGELOG.md#changelog).

### Configuration and Data Storage

Data and configuration are stored in the `.signer` directory by default. If you
run `tree .signer`, you will see:

```text
.signer
├── .openai_config.json  # Optional LLM configuration
├── data.sqlite3  # SQLite check-in record database
├── monitors  # Monitor tasks
│   ├── my_monitor  # Monitor task name
│       └── config.json  # Monitor configuration
├── users
│   └── 123456789
│       ├── latest_chats.json  # Recently fetched chats
│       └── me.json  # Personal profile
└── signs  # Check-in tasks
    └── linuxdo  # Check-in task name
        ├── config.json  # Check-in configuration
        ├── 123456789
        │   └── sign_record.json  # Legacy JSON check-in records (still supported for migration)
        └── sign_record.json  # Even older JSON path (still supported for migration)

5 directories, 6 files
```

After migrating to SQLite, new check-in records are written only to
`data.sqlite3`, but old `sign_record.json` files can still be read. If legacy
JSON is detected while running a task, the program prints a notice and tries to
import that task's historical records into SQLite automatically.

### Accounts and Schedules for Web Check-in Tasks

Edit any task under Tasks, including the built-in `chatuserfl_hourly` and newly
created tasks, and select one or more execution accounts or choose all saved
accounts. Both the simple and advanced editors support daily time, custom cron,
and elapsed intervals with random delay. The advanced editor keeps action JSON
separate from the schedule controls and follows `sign_at` unless another daily
time or cron schedule is selected. Saved changes take effect without restarting
the worker.
All-account mode also includes accounts logged in later. Existing setups keep
the account named by `TG_ACCOUNT`, defaulting to `my_account`.
Each account keeps its own button cache, result and next execution time. An
account failure does not block the others. New daily or cron tasks wait for the
next scheduled time, while new interval tasks run immediately. Run Now processes
only due, new or failed accounts and preserves waiting accounts. The Logs page shows account
status and the latest 100 attempts per account with results, completion times
and scheduled next times. Replies without confirmation are labeled separately.
Account selectors and execution details show the Telegram display name and ID;
the existing session alias remains the task binding.

### Change the Panel Password

Open Settings and click Change Password. Enter the current panel password and
confirm a new password of at least eight characters. Saving signs out all open
panel pages. The initial password is `TG_SIGNER_GUI_AUTHCODE`; subsequent changes
persist as salted password verification data in `panel-auth.json` in the data
directory, including across restarts and Docker updates. Keep this file during
migration. This password is independent of Telegram two-step verification.

## License and attribution

This fork is distributed under GPL-3.0-only. Amchii’s upstream copyright notice and BSD-3-Clause terms are retained. The combined image includes Mihomo under GPLv3. License texts, third-party attribution, and source availability information are included in this repository.

[GPLv3 license](./LICENSE) · [Third-party notices](./THIRD_PARTY_NOTICES.md) · [Upstream tg-signer](https://github.com/amchii/tg-signer) · [Mihomo source](https://github.com/MetaCubeX/mihomo/tree/v1.19.34)
