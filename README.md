# TG Signer Panel

[English](./README_EN.md)

基于 Amchii 的 `tg-signer` 开发的 Telegram 签到面板。这个版本增加了适配手机的控制台、多账号任务、统一后台调度、签到记录与订阅代理管理。网页、Mihomo 代理和任务调度运行在同一个 `tg-signer` 容器中。上游项目见文末说明。

## 单容器部署

服务器需安装 Git、Docker Engine 和 Docker Compose v2。在 Linux 终端执行以下命令。

```sh
git clone https://github.com/xiumueye/tg-signer-panel.git
cd tg-signer-panel
docker volume create docker_signer-data
docker volume create docker_mihomo-data
docker volume create docker_signer-logs
sh docker/deploy.sh start
cat docker/.env
```

首次启动会构建镜像，并在 `docker/.env` 生成面板授权码。默认访问 `http://127.0.0.1:8080`。从其他电脑访问服务器时，编辑 `docker/.env`，设置 `TG_SIGNER_BIND_HOST=0.0.0.0` 和所需的 `TG_SIGNER_WEB_PORT`，再执行 `sh docker/deploy.sh start`。使用授权码登录后，在“设置 → 修改密码”更换面板密码。

导入订阅并应用节点，然后登录 Telegram 账号、新建签到任务。后台调度随容器自动启动，当前按 `Asia/Shanghai` 时区执行。安装、任务填写、更新、备份恢复和旧版迁移的完整步骤见部署教程。

[完整部署教程](./docs/deployment.md) · [Docker 命令与上游部署说明](./docker/README.md)

### 功能

- 每日定时和随机误差时间签到
- 所有签到任务共享账号范围、每日/自定义/周期调度、暂停恢复与运行历史，由容器内的后台调度统一执行
- 根据配置的文本点击键盘
- 调用AI进行图片识别并点击键盘
- 个人、群组、频道消息监控、转发与自动回复
- 根据配置执行动作流
- 自动化规则引擎（message/timer/startup 触发 + handler 链）

  **...**

### 上游 CLI 安装

需要Python3.10及以上

```sh
pip install -U tg-signer
```

或者为了提升程序速度：

```sh
pip install "tg-signer[speedup]"
```

启用 YAML 配置支持：

```sh
pip install "tg-signer[yaml]"
```
#### WebUI
tg-signer附带了一个WebUI，安装命令:
```sh
pip install "tg-signer[gui]"
```

![webgui](./assets/webui.jpeg)


### Docker

#### GitHub Container Registry
上游 Amchii 在 GitHub Container Registry 提供 `ghcr.io/amchii/tg-signer:<tag>`（CLI）和 `ghcr.io/amchii/tg-signer:<tag>-webui`（CLI + WebUI）。本仓库的增强面板通过上方单容器步骤从源码构建。

#### 本地
如果需要自行构建镜像，本地 build 方式仍然保留，见 [docker](./docker) 目录下的 Dockerfile 和 [README](./docker/README.md) 。

### 使用方法

```
Usage: tg-signer [OPTIONS] COMMAND [ARGS]...

  使用<子命令> --help查看使用说明

子命令别名:
  run_once -> run-once
  send_text -> send-text

Options:
  -l, --log-level [debug|info|warn|error]
                                  日志等级, `debug`, `info`, `warn`, `error`
                                  [default: info]
  --log-file PATH                 日志文件路径, 可以是相对路径  [default: logs/tg-
                                  signer.log]
  --log-dir PATH                  日志文件目录, 可以是相对路径  [default: logs]
  -p, --proxy TEXT                代理地址, 例如: socks5://127.0.0.1:1080,
                                  会覆盖环境变量`TG_PROXY`的值  [env var: TG_PROXY]
  --session_dir PATH              存储TG Sessions的目录, 可以是相对路径  [default: .]
  -a, --account TEXT              自定义账号名称，对应session文件名为<account>.session  [env
                                  var: TG_ACCOUNT; default: my_account]
  -w, --workdir PATH              tg-signer工作目录，用于存储配置和签到记录等  [default:
                                  .signer]
  --session-string TEXT           Telegram Session String,
                                  会覆盖环境变量`TG_SESSION_STRING`的值  [env var:
                                  TG_SESSION_STRING]
  --in-memory                     是否将session存储在内存中，默认为False，存储在文件
  --help                          Show this message and exit.

Commands:
  export                  导出配置，默认为输出到终端。
  import                  导入配置，默认为从终端读取。
  list                    列出已有配置
  list-members            查询聊天（群或频道）的成员, 频道需要管理员权限
  list-folders            列出 Telegram 普通对话 Folder
  list-sign-records       列出最近N条签到记录
  list-topics             列出群组话题ID（message_thread_id）
  list-schedule-messages  显示已配置的定时消息
  llm-config              配置大模型API
  login                   登录账号（用于获取session）
  migrate-sign-records    将签到记录从 JSON 迁移到 SQLite（默认保留原...
  logout                  登出账号并删除session文件
  automation              配置和运行自动化规则（推荐，覆盖monitor能力）
  monitor                 配置和运行监控
  multi-run               使用一套配置同时运行多个账号
  reconfig                重新配置
  run                     根据任务配置运行签到
  run-once                运行一次签到任务，即使该签到任务今日已执行过
  schedule-messages       批量配置Telegram自带的定时发送消息功能
  send-dice               发送一次DICE消息, 请确保当前会话已经"见过"该`chat_id`。...
  send-text               发送一次文本消息, 请确保当前会话已经"见过"该`chat_id`
  version                 Show version
  webgui                  启动一个WebGUI（需要通过`pip install "tg-signer[gui]"`安装相关依赖）

```

例如:

```sh
tg-signer run
tg-signer run my_sign  # 不询问，直接运行'my_sign'任务
tg-signer run-once my_sign  # 直接运行一次'my_sign'任务
tg-signer list-folders  # 列出 Telegram 普通 Folder 的 ID、名称和显式对话数量
tg-signer login --from-folder Sign  # 登录账号并从 Sign Folder 发现对话
tg-signer run --from-folder Sign my_sign  # 从 Sign Folder 发现对话后运行任务
tg-signer list-sign-records linuxdo -n 5  # 查看任务 linuxdo 最近 5 条签到记录
tg-signer migrate-sign-records  # 将.signer/signs 下的签到记录迁移到 SQLite
tg-signer send-text 8671234001 /test  # 向chat_id为'8671234001'的聊天发送'/test'文本
tg-signer send-text @neo /test  # 向username为'@neo'的聊天发送'/test'文本
tg-signer send-text --message-thread-id 1 -- -1003763902761 checkin  # 发送到群组话题(message_thread_id=1)
tg-signer send-text -- -10006758812 浇水  # 对于负数需要使用POSIX风格，在短横线'-'前方加上'--'
tg-signer send-text --delete-after 1 8671234001 /test  # 向chat_id为'8671234001'的聊天发送'/test'文本, 并在1秒后删除发送的消息
tg-signer list-members --chat_id -1001680975844 --admin  # 列出频道的管理员
tg-signer list-topics --chat_id -1003763902761 --limit 50  # 列出群组话题及message_thread_id
tg-signer schedule-messages --crontab '0 0 * * *' --next-times 10 -- -1001680975844 你好  # 在未来10天的每天0点向'-1001680975844'发送消息
tg-signer schedule-messages --crontab '0 0 * * *' --next-times 3 --message-thread-id 1 -- -1003763902761 你好  # 配置群组话题的定时消息
tg-signer automation init my_auto  # 初始化自动化模板
tg-signer automation run my_auto  # 运行自动化任务
tg-signer monitor run  # 配置个人、群组、频道消息监控与自动回复
tg-signer multi-run -a account_a -a account_b same_task  # 使用'same_task'的配置同时运行'account_a'和'account_b'两个账号
tg-signer webgui --auth-code averycomplexcode  # 启动一个WebGUI
```

### 自动化规则（automation）

推荐使用 `tg-signer automation` 统一管理自动化规则（覆盖 monitor 能力）。

```sh
tg-signer automation init my_auto
# 编辑 .signer/automations/my_auto/config.json
tg-signer automation run my_auto
```

更多详细使用说明与示例见：`docs/automation_usage.md`

### 配置代理（如有需要）

`tg-signer`不读取系统代理，可以使用环境变量 `TG_PROXY`或命令参数`--proxy`进行配置

省略端口时，SOCKS4/5 默认使用 `1080`，HTTP 默认使用 `8080`。

例如：

```sh
export TG_PROXY=socks5://127.0.0.1:7890
```

#### 导入订阅并选择节点

此副本的 WebUI 新增“订阅与代理”：填写订阅 URL，点击“导入订阅”，选择节点后点击“应用节点”。支持更新订阅、刷新节点、测速和停用。容器内的 Mihomo 核心解析订阅，支持 Clash YAML、URI 列表和 Base64 订阅。

使用附带的 Docker Compose 在一个 `tg-signer` 容器中运行网页、Mihomo 代理和全部签到任务的调度。全新部署先按 Docker 说明创建三个数据卷，再执行以下命令。

```sh
sh docker/deploy.sh start
cat docker/.env
```

脚本首次生成并保存随机授权码到 `docker/.env`。网页默认监听本机 `8080` 端口，使用该授权码登录；服务器访问可在文件里设置 `TG_SIGNER_BIND_HOST=0.0.0.0` 后重新部署。核心控制接口和代理端口仅供容器内部访问。订阅、任务和会话保存到 `signer-data` 卷，核心节点选择保存到 `mihomo-data` 卷，运行日志保存到 `signer-logs` 卷；不要将这些数据公开。该配置专供本项目使用，导入订阅会重载它，勿连接共享的 Mihomo 实例。

本机直接运行时，先执行 `python -m tg_signer.proxy --workdir .signer`，用 Mihomo 启动生成的 `.signer/mihomo/config.yaml`，再运行 `tg-signer --workdir .signer webgui`。默认核心控制端口为 `9090`，SOCKS 端口为 `7893`。高级设置应与已经启动的核心一致。

已应用的节点供同一工作目录中新启动的签到任务使用，优先级是 `--proxy`、`TG_PROXY`、网页保存的代理。修改后重启已运行任务以重新读取设置；节点切换对新连接生效。停用仅停止程序使用该代理，不会关闭专用核心。

在网页“账号登录”页填写带国家区号的手机号，点击“获取验证码”，再提交收到的验证码。开启两步验证的账号还会要求输入密码。账号默认名为 `my_account`，会话与用户信息保存在当前工作目录，后续任务需使用相同的 `--workdir`、`--session_dir` 和账号名称。登录使用已应用的代理设置；也可以在“登录设置”中填写临时 SOCKS/HTTP 代理 URL。验证码和密码不写入浏览器存储，取消或五分钟无操作会关闭登录连接。网页授权码只控制面板访问，与 Telegram 账号登录分开。

这份 Compose 会初始化 `@chatuserfl_bot` 的“立即签到”任务，默认每 `3600 + 随机 60–120` 秒点击一次，不重复发送 `/start`。先在 Telegram 中打开机器人，让历史消息里有该按钮。容器启动时会一起启动调度，`hourly` 命令保留为启动整个容器的兼容入口。

```sh
sh docker/deploy.sh hourly
# 以后在原目录更新源码并保留 docker/.env 后：
sh docker/deploy.sh update
```

容器内的后台调度会扫描 `signs/` 下的全部签到任务，按每个任务保存的账号范围和调度计划分别运行，并保留各账号的下次运行时间与历史。没有历史记录的新每日定时或 cron 任务会等到下一次计划时间，周期签到会立即尝试。支持每天定时、自定义 cron 和带随机延迟的周期间隔。默认账号为 `my_account`，其他名称需同步设置 `docker/.env` 的 `TG_ACCOUNT`。服务器承担 TG 连接，手机无需保持在线。完整部署、暂停、日志与更新步骤见 [Docker 说明](./docker/README.md)。

任意签到任务的绿色运行按钮都会执行该任务中已到期、首次运行或失败待重试的账号。未到期的账号会跳过，保留原结果和下次时间。统一调度器会在五秒内接收请求，没有运行时由网页启动。执行中重复点击会合并，实际执行的账号按各自完成时间和当前调度规则更新“下次运行时间”。连接失败或超时会显示错误并安排下一次尝试。一体容器会同时管理网页、代理和后台调度的生命周期。

所有任务的“操作”栏和手机任务标题旁都提供运行、暂停、恢复、编辑和删除按钮。暂停会让当前正在执行的账号收尾，不再启动后续账号，并取消待处理的手动运行请求；账号结果和下次时间保持不变。暂停状态保存在数据目录，容器重启或更新后仍然有效。恢复只按各账号原计划处理到期账号，不会强制重跑未到期的账号；暂停期间手动运行会被阻止。

### 登录

```sh
tg-signer login
```

根据提示输入手机号码和验证码进行登录并获取最近的聊天列表，确保你想要签到的聊天在列表内。
签到任务里的`chat_id`同时支持整数ID和以`@`开头的username，例如`@neo`。
对于论坛群组，登录输出中会额外打印每个话题的 `message_thread_id`，可直接用于 `--message-thread-id`。

如果目标对话不在最近列表中，可以在 Telegram 新建一个普通 Folder，手动把目标对话加入其中，然后按名称或 ID 加载：

```sh
tg-signer list-folders
tg-signer login --from-folder Sign
# 名称重复时使用 ID
tg-signer login --from-folder 2
```

`--from-folder` 表示“从 Folder 发现对话”，也适用于 `run`、`run-once`、`multi-run`、`automation run` 和 `monitor run`。指定后会加载 Folder 中所有手动加入或置顶的对话，`--num-of-dialogs` 不再生效。当前不支持按联系人、非联系人、机器人、群组或频道等动态规则生成成员的 Folder；请使用只包含手动添加对话的普通 Folder。

### 时区

调度相关命令（如 `run` 和 `schedule-messages`）会按以下顺序解析时区：

1. 环境变量 `TZ`
2. Python 识别到的本地时区
3. 默认回退到 `Asia/Shanghai`

如果你需要按特定时区计算下次执行时间，直接在运行前设置 `TZ` 即可。

### 获取群组话题 ID

```sh
tg-signer list-topics --chat_id -1003763902761
```

会输出该论坛群组可见话题的 `message_thread_id`、标题及状态，便于配置签到到指定话题。

### 发送一次消息

```sh
tg-signer send-text 8671234001 hello  # 向chat_id为'8671234001'的聊天发送'hello'文本
tg-signer send-text @neo hello  # 向username为'@neo'的聊天发送'hello'文本
```

### 运行签到任务

```sh
tg-signer run
```

或预先执行任务名：

```sh
tg-signer run linuxdo
```

根据提示进行配置即可。

#### 示例：

```
开始配置任务<linuxdo>
第1个签到
一. Chat ID（登录时最近对话输出中的ID或@username）: 7661096533
二. Chat名称（可选）: jerry bot
三. 是否发送到话题（message_thread_id）？(y/N)：y
四. message_thread_id: 1
五. 开始配置<动作>，请按照实际签到顺序配置。
  1: 发送普通文本
  2: 发送Dice类型的emoji
  3: 根据文本点击键盘
  4: 根据图片选择选项
  5: 回复计算题

第1个动作:
1. 输入对应的数字选择动作: 1
2. 输入要发送的文本: checkin
3. 是否继续添加动作？(y/N)：y
第2个动作:
1. 输入对应的数字选择动作: 3
2. 键盘中需要点击的按钮文本: 签到
3. 是否继续添加动作？(y/N)：y
第3个动作:
1. 输入对应的数字选择动作: 4
图片识别将使用大模型回答，请确保大模型支持图片识别。
2. 是否继续添加动作？(y/N)：y
第4个动作:
1. 输入对应的数字选择动作: 5
计算题将使用大模型回答。
2. 是否继续添加动作？(y/N)：y
第5个动作:
1. 输入对应的数字选择动作: 2
2. 输入要发送的骰子（如 🎲, 🎯）: 🎲
3. 是否继续添加动作？(y/N)：n
在运行前请通过环境变量正确设置`OPENAI_API_KEY`, `OPENAI_BASE_URL`。默认模型为"gpt-4o", 可通过环境变量`OPENAI_MODEL`更改。
六. 等待N秒后删除签到消息（发送消息后等待进行删除, '0'表示立即删除, 不需要删除直接回车）, N: 10
╔════════════════════════════════════════════════╗
║ Chat ID: 7661096533                            ║
║ Name: jerry bot                                ║
║ Message Thread ID: 1                           ║
║ Delete After: 10                               ║
╟────────────────────────────────────────────────╢
║ Actions Flow:                                  ║
║ 1. [发送普通文本] Text: checkin                ║
║ 2. [根据文本点击键盘] Click: 签到              ║
║ 3. [根据图片选择选项]                          ║
║ 4. [回复计算题]                                ║
║ 5. [发送Dice类型的emoji] Dice: 🎲              ║
╚════════════════════════════════════════════════╝
第1个签到配置成功

继续配置签到？(y/N)：n
每日签到时间（time或crontab表达式，如'06:00:00'或'0 6 * * *'）:
签到时间误差随机秒数（默认为0）: 300
```

### 配置与运行监控
说明：monitor 为 legacy 功能，推荐使用 `tg-signer automation` 统一管理自动化规则。

```sh
tg-signer monitor run my_monitor
```

根据提示进行配置。

#### 示例：

```
开始配置任务<my_monitor>
聊天chat id和用户user id均同时支持整数id和字符串username, username必须以@开头，如@neo

配置第1个监控项
1. Chat ID（登录时最近对话输出中的ID）: -4573702599
2. 匹配规则('exact', 'contains', 'regex', 'all'): contains
3. 规则值（不可为空）: kfc
4. 只匹配来自特定用户ID的消息（多个用逗号隔开, 匹配所有用户直接回车）: @neo
5. 默认发送文本: V Me 50
6. 从消息中提取发送文本的正则表达式:
7. 等待N秒后删除签到消息（发送消息后等待进行删除, '0'表示立即删除, 不需要删除直接回车）, N:
继续配置？(y/N)：y

配置第2个监控项
1. Chat ID（登录时最近对话输出中的ID）: -4573702599
2. 匹配规则('exact', 'contains', 'regex'): regex
3. 规则值（不可为空）: 参与关键词：「.*?」
4. 只匹配来自特定用户ID的消息（多个用逗号隔开, 匹配所有用户直接回车）: 61244351
5. 默认发送文本:
6. 从消息中提取发送文本的正则表达式: 参与关键词：「(?P<keyword>(.*?))」\n
7. 发送文本模板（可用{extracted}/{group1}/命名分组；不需要则直接回车）: 我要参与 {keyword}
8. 等待N秒后删除签到消息（发送消息后等待进行删除, '0'表示立即删除, 不需要删除直接回车）, N: 5
继续配置？(y/N)：y

配置第3个监控项
1. Chat ID（登录时最近对话输出中的ID）: -4573702599
2. 匹配规则(exact, contains, regex, all): all
3. 只匹配来自特定用户ID的消息（多个用逗号隔开, 匹配所有用户直接回车）:
4. 总是忽略自己发送的消息（y/N）: y
5. 默认发送文本（不需要则回车）:
6. 是否使用AI进行回复(y/N): n
7. 从消息中提取发送文本的正则表达式（不需要则直接回车）:
8. 是否通过Server酱推送消息(y/N): n
9. 是否需要转发到外部（UDP, Http）(y/N): y
10. 是否需要转发到UDP(y/N): y
11. 请输入UDP服务器地址和端口（形如`127.0.0.1:1234`）: 127.0.0.1:9999
12. 是否需要转发到Http(y/N): y
13. 请输入Http地址（形如`http://127.0.0.1:1234`）: http://127.0.0.1:8000/tg/user1/messages
继续配置？(y/N)：n

```

#### 示例解释：

1. 聊天`chat id`和用户`user id`均同时支持整数**id**和字符串**username**, username**必须以@开头** 如"neo"输入"@neo"，注意*
   *username** 可能不存在，示例中`chat id`为-4573702599表示规则只对-4573702599对应的聊天有效。

2. 匹配规则，目前皆**忽略大小写**：

    1. `exact` 为精确匹配，消息必须精确等于该值。

    2. `contains` 为包含匹配，如contains="kfc"，那么只要收到的消息中包含"kfc"如"I like MacDonalds rather than KfC"
       即匹配到（注意忽略了大小写）

    3. `regex` 为正则，参考  [Python正则表达式](https://docs.python.org/zh-cn/3/library/re.html) ，在消息中有**搜索到该正则即匹配
       **，示例中的 "参与关键词：「.*?」" 可以匹配消息： "新的抽奖已经创建...
       参与关键词：「我要抽奖」

       建议先私聊机器人"

    4. 可以只匹配来自特定用户的消息，如群管理员而不是随便什么人发布的抽奖消息

    5. 可以设置默认发布文本， 即只要匹配到消息即默认发送该文本

    6. 提取发布文本的正则，例如 "参与关键词：「(?P<keyword>.*?)」\n" ，注意用括号`(...)` 捕获要提取的文本，
       可以捕获第3点示例消息的关键词"我要抽奖"并自动发送。若配置了发送文本模板，可用 `{extracted}` 或
       `{group1}` 引用第一个捕获组，也可用 `{keyword}` 引用命名分组，例如模板 `我要参与 {keyword}` 会发送
       `我要参与 我要抽奖`。

3. 消息Message结构参考:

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
        "title": "测试组",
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
    "text": "test, 测试",
    "video_processing_pending": false,
    "outgoing": false
}
```

#### 示例运行输出：

```
[INFO] [tg-signer] 2024-10-25 12:29:06,516 core.py 458 开始监控...
[INFO] [tg-signer] 2024-10-25 12:29:37,034 core.py 439 匹配到监控项：MatchConfig(chat_id=-4573702599, rule=contains, rule_value=kfc), default_send_text=V me 50, send_text_search_regex=None
[INFO] [tg-signer] 2024-10-25 12:29:37,035 core.py 442 发送文本：V me 50
[INFO] [tg-signer] 2024-10-25 12:30:02,726 core.py 439 匹配到监控项：MatchConfig(chat_id=-4573702599, rule=regex, rule_value=参与关键词：「.*?」), default_send_text=None, send_text_search_regex=参与关键词：「(?P<keyword>(.*?))」\n
[INFO] [tg-signer] 2024-10-25 12:30:02,727 core.py 442 发送文本：我要抽奖
[INFO] [tg-signer] 2024-10-25 12:30:03,001 core.py 226 Message「我要抽奖」 to -4573702599 will be deleted after 5 seconds.
[INFO] [tg-signer] 2024-10-25 12:30:03,001 core.py 229 Waiting...
[INFO] [tg-signer] 2024-10-25 12:30:08,260 core.py 232 Message「我要抽奖」 to -4573702599 deleted!
```

### 版本变动日志

版本变动日志已移至 [CHANGELOG.md](CHANGELOG.md#版本变动日志)。

### 配置与数据存储位置

数据和配置默认保存在 `.signer` 目录中。然后运行 `tree .signer`，你将看到：

```
.signer
├── .openai_config.json  # 可选，大模型配置
├── data.sqlite3  # SQLite 签到记录库
├── monitors  # 监控
│   ├── my_monitor  # 监控任务名
│       └── config.json  # 监控配置
├── users
│   └── 123456789
│       ├── latest_chats.json  # 获取的最近对话
│       └── me.json  # 个人信息
├── automations  # 自动化规则
│   ├── my_auto  # 自动化任务名
│       ├── config.json  # 自动化配置
│       └── state.json  # 运行状态
└── signs  # 签到任务
    └── linuxdo  # 签到任务名
        ├── config.json  # 签到配置
        ├── 123456789
        │   └── sign_record.json  # 旧版 JSON 签到记录（兼容迁移）
        └── sign_record.json  # 更旧版 JSON 路径（兼容迁移）

```

迁移到 SQLite 后，新的签到记录只写入 `data.sqlite3`，但仍兼容读取旧
`sign_record.json`。当运行任务时如果检测到旧 JSON，程序会输出提示并尝试将该任务
的历史记录自动导入 SQLite。

### 网页签到任务的执行账号与调度

在“签到任务”编辑任意任务（包括内置的 `chatuserfl_hourly` 和新建任务），
都可以通过“执行账号”选择一个或多个账号，也可选择“全部已登录账号”。
简洁配置和高级配置都能设置每天定时、自定义 cron 或带随机延迟的周期签到；复杂动作继续在高级 JSON 中编辑，执行时间使用独立控件。高级配置默认沿用 JSON 中的 `sign_at`，选择每天定时或自定义 cron 时更新该值，选择周期签到时使用单独的间隔设置。保存后后台自动读取
账号范围和调度配置，全部账号模式会自动加入以后新登录的账号。未设置账号文件时
保留 `TG_ACCOUNT` 指定的原账号，默认为 `my_account`。
每个账号分别保存按钮、执行结果和下次时间；单个账号失败不影响其他账号。
点击运行按钮后只执行已到期、首次运行或失败待重试的账号；等待中的账号保持原有计划。没有历史记录的新每日定时或 cron 任务会等到下一次计划时间；周期签到的新账号会立即执行。日志页按账号展示当前状态及执行历史，每个账号保留最近 100 次结果、完成时间和当次安排的下次时间；未确认成功的机器人回复会单独标明。
账号选择和运行详情显示 TG 昵称及 ID，内部会话名称继续用于任务绑定。

### 修改面板登录密码

在“设置 → 修改密码”输入当前面板密码、新密码及确认密码。新密码至少 8 个字符，
保存后所有已打开的面板页面需要重新登录。首次密码仍为 `TG_SIGNER_GUI_AUTHCODE`；
改密后使用数据目录内 `panel-auth.json` 的加盐密码校验值，重启或 Docker 更新仍有效。
迁移时保留此文件；它独立于 Telegram 两步验证密码。

## 许可证与来源

本分支以 GPL-3.0-only 分发，保留 Amchii 上游代码的 BSD-3-Clause 版权声明和许可条款。单容器镜像打包了 GPLv3 的 Mihomo。许可证及第三方组件的源码获取说明随仓库提供。

[GPLv3 许可证](./LICENSE) · [第三方声明](./THIRD_PARTY_NOTICES.md) · [上游 tg-signer](https://github.com/amchii/tg-signer) · [Mihomo 源码](https://github.com/MetaCubeX/mihomo/tree/v1.19.34)
