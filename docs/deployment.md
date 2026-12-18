# 单容器部署教程

本教程使用本仓库源码构建，在一个名为 `tg-signer` 的容器中运行网页、Mihomo 代理和签到调度。账号会话、任务配置、记录、面板登录信息和代理数据持久化到三个 Docker 卷。

## 准备环境

准备能持续运行的 Linux 服务器或 NAS，安装 Git、Docker Engine 和 Docker Compose v2，确认当前用户能执行以下命令。

```sh
git --version
docker version
docker compose version
```

服务器需要能够下载 GitHub 源码、Docker 基础镜像和 Python 依赖。镜像构建使用 Python 3.12、NiceGUI 4.1.0 和 Mihomo v1.19.34。

## 下载与首次启动

在服务器终端执行以下命令。

```sh
git clone https://github.com/xiumueye/tg-signer-panel.git
cd tg-signer-panel
docker volume create docker_signer-data
docker volume create docker_mihomo-data
docker volume create docker_signer-logs
sh docker/deploy.sh start
```

首次启动会构建 `tg-signer-allinone:latest` 镜像，并自动创建 `docker/.env`。构建完成后查看服务状态和初始授权码。

```sh
sh docker/deploy.sh status
cat docker/.env
```

容器状态会从 `starting` 变为 `healthy`。也可直接检查容器和健康探针。

```sh
docker inspect --format '{{.State.Status}} / {{.State.Health.Status}}' tg-signer
docker exec tg-signer python /app/docker/run_container.py --healthcheck
```

健康探针成功时退出码为 `0`。初始化只会补充缺失文件，后续启动继续使用数据卷中的配置。

## 配置网页访问

默认只允许服务器本机通过 `http://127.0.0.1:8080` 访问。在服务器或 NAS 上部署时，使用文本编辑器打开 `docker/.env`，调整下列设置。

| 设置 | 默认值 | 用途 |
| --- | --- | --- |
| `TG_SIGNER_GUI_AUTHCODE` | 首次自动生成 | 首次登录网页的授权码 |
| `TG_SIGNER_BIND_HOST` | `127.0.0.1` | 设置为 `0.0.0.0` 可通过服务器地址访问 |
| `TG_SIGNER_WEB_PORT` | `8080` | 宿主机的网页端口，可改为其他空闲端口 |
| `TG_ACCOUNT` | `my_account` | 未单独选择执行账号时使用的会话名称 |

例如，将访问配置改为以下值，同时保留文件内生成的授权码。

```dotenv
TG_SIGNER_BIND_HOST=0.0.0.0
TG_SIGNER_WEB_PORT=8080
TG_ACCOUNT=my_account
```

保存后执行 `sh docker/deploy.sh start`，浏览器打开 `http://服务器IP:8080`。如果修改了 `TG_SIGNER_WEB_PORT`，相应替换端口。防火墙需允许你的设备访问这个端口。公网访问时可在前面配置 HTTPS 反向代理。

使用 `TG_SIGNER_GUI_AUTHCODE` 登录，在“设置 → 修改密码”中设置至少 8 个字符的新密码。改密后所有已打开的面板会退出登录。密码校验数据保存在 `/data/panel-auth.json`，更新或迁移时随数据卷一起保留。

当前单容器镜像和后台调度均使用 `Asia/Shanghai`，即北京时间 UTC+8。每天执行时间和 cron 均按这个时区计算。后台调度在程序中显式固定了时区，修改 `.env` 中的 `TZ` 不会改变它。

## 导入代理和登录 Telegram

1. 在面板打开“订阅与代理”，填写可供服务器访问的订阅 URL，点击“导入订阅”。
2. 刷新节点，按需测速，选中节点并点击“应用节点”。
3. 打开“账号”，点击登录，输入包含国家区号的手机号。
4. 获取并提交 Telegram 验证码。账号启用了两步验证时，再输入对应密码。
5. 确认账号显示已登录，再将它分配给签到任务。

网页登录密码、Telegram 验证码和 Telegram 两步验证密码分别用于不同的登录步骤。代理和 Telegram 连接运行在服务器上，手机关闭浏览器后任务仍会执行。

容器内部代理控制地址为 `http://127.0.0.1:9090`，SOCKS 地址为 `127.0.0.1:7893`。旧配置中保存的 `mihomo` 主机名也会解析到同一个容器。Compose 只发布网页端口。

## 新建和填写签到任务

在“签到任务”中新建任务，选择“执行账号”，然后填写机器人或群组及动作。也可选择“全部已登录账号”，以后新增的账号会自动纳入任务。

| 字段 | 示例 | 填写方法 |
| --- | --- | --- |
| 机器人/群组 | `@example_checkin_bot` | 填写 Telegram 机器人的完整用户名 |
| 机器人/群组 | `@example_group` | 公开群组或频道可填写用户名 |
| 机器人/群组 | `-1001234567890` | 私有群组、超级群或频道可填写数字聊天 ID，保留负号 |
| 动作 | 发送消息 | 对要求发送命令的目标选择该动作 |
| 消息内容 | `/checkin` | 按目标机器人的实际签到命令填写 |
| 动作 | 点击按钮 | 对已经存在签到按钮的对话选择该动作 |
| 按钮文字 | `签到` | 填写目标消息中按钮显示的文字 |

上表中的用户名、群组 ID 和命令仅用于演示。填写自己实际使用的目标。账号需要先与机器人建立对话，或加入并能访问目标群组。可以在“账号”的最近聊天列表核对聊天 ID，命令行也提供 `tg-signer list-folders` 和 `tg-signer list-topics` 等查询入口。

对于话题群，高级配置中的 `message_thread_id` 填写话题 ID。复杂动作、多步交互或多个目标使用高级 JSON 配置。

内置的 `chatuserfl_hourly` 使用 `@chatuserfl_bot` 的“立即签到”按钮。首次使用前先在 Telegram 打开机器人，确保聊天记录里已有该按钮。它默认每 `3600 + 随机 60–120` 秒执行一次。

### 执行时间

| 模式 | 示例 | 行为 |
| --- | --- | --- |
| 每天定时 | `06:00` | 每天北京时间 06:00 执行 |
| 自定义时间 | `0 6 * * *` | 每天北京时间 06:00 执行 |
| 自定义时间 | `0 */6 * * *` | 每天 00:00、06:00、12:00、18:00 执行 |
| 周期签到 | 间隔 `3600`，额外延迟 `60` 到 `120` 秒 | 每次完成后等待约 3660–3720 秒再执行 |

保存后后台调度会自动发现任务和读取修改。新的每天定时或 cron 任务等待下一次计划时间，新的周期任务会立即尝试执行。点击运行按钮会处理已到期、首次运行或失败待重试的账号，其他账号继续使用原计划。

暂停单个任务使用网页中的暂停按钮。日志页可按任务、账号和结果查看执行历史与下次时间。

## 日常管理

以下命令均在仓库根目录执行。

```sh
# 查看容器和健康状态
sh docker/deploy.sh status

# 查看并持续跟踪日志，Ctrl+C 退出查看
sh docker/deploy.sh logs

# 停止整个容器
sh docker/deploy.sh stop

# 启动容器
sh docker/deploy.sh start
```

`hourly` 命令保留为启动整个容器的兼容入口。暂停签到任务使用网页操作。常驻服务异常退出时，管理进程会停止其余服务并退出，Docker 根据 `unless-stopped` 策略重新启动容器。停止容器时会依次关闭调度、网页和代理，Compose 为此提供 120 秒退出时间。

### 更新

更新前按下节备份数据，保留 `docker/.env`，然后执行以下命令。

```sh
git pull --ff-only
sh docker/deploy.sh update
sh docker/deploy.sh status
```

更新会重新构建当前源码，并挂载原数据卷。手动修改过源码时，先处理 Git 提示的冲突再部署。PyPI 和 `ghcr.io/amchii/tg-signer` 对应上游发布，增强面板通过这个仓库的源码构建。

## 数据卷与备份

| 默认卷名 | 容器内路径 | 保存内容 |
| --- | --- | --- |
| `docker_signer-data` | `/data` | Telegram 会话、账号资料、任务、记录、订阅和面板登录信息 |
| `docker_mihomo-data` | `/root/.config/mihomo` | 代理提供者缓存、核心数据和节点选择 |
| `docker_signer-logs` | `/app/logs` | 签到与调度日志 |

三个卷均为 `external`。可通过 `docker/.env` 的 `TG_SIGNER_DATA_VOLUME`、`TG_SIGNER_MIHOMO_VOLUME` 和 `TG_SIGNER_LOGS_VOLUME` 改用其他已有卷。下方示例使用默认卷名，使用自定义名称时同步替换命令中的卷名。

### 备份

在仓库根目录执行以下命令。先停止容器，使 SQLite、账号会话和运行状态保持一致，再导出三个卷与 `.env`。备份保存到仓库外的个人目录，同时记录源码提交和已部署镜像 ID。备份前确认当前源码与部署版本一致，有本地修改时另外保留对应源码。

```sh
set -eu
backup_dir="$HOME/tg-signer-backups/$(date +%Y%m%d-%H%M%S)"
umask 077
mkdir -p "$HOME/tg-signer-backups"
mkdir "$backup_dir"
sh docker/deploy.sh stop
cp docker/.env "$backup_dir/panel.env"
git rev-parse HEAD > "$backup_dir/source-commit.txt"
docker inspect --format '{{.Image}}' tg-signer > "$backup_dir/image-id.txt"

for volume_name in docker_signer-data docker_mihomo-data docker_signer-logs; do
    docker volume inspect "$volume_name" >/dev/null
    if [ -n "$(docker ps -q --filter "volume=$volume_name")" ]; then
        printf 'Stop containers using volume %s before backup.\n' "$volume_name" >&2
        exit 1
    fi
    docker run --rm --network none \
        --mount "type=volume,src=$volume_name,dst=/source,readonly" \
        --mount "type=bind,src=$backup_dir,dst=/backup" \
        alpine:3.22.2 tar -C /source -cpf "/backup/$volume_name.tar" .
done

sh docker/deploy.sh start
printf '%s\n' "$backup_dir"
```

备份包含可用于访问 Telegram 账号的会话和代理订阅信息，应作为私密文件保存。恢复时同时保留三份 tar、`panel.env`、`source-commit.txt` 和 `image-id.txt`。如果导出中途报错，修复后重新备份，完成前让使用这些卷的容器保持停止。

### 恢复到新卷

准备 `source-commit.txt` 对应提交的源码，进入仓库根目录。恢复到另一台主机前，停止原主机上的调度，让账号会话由一个部署使用。把 `backup_dir` 改为实际备份目录，命令需在 Docker 所在的服务器运行，该路径应是服务器上的绝对路径。以下命令会先校验备份，再停止当前容器，保留已有 `.env`，创建新卷，并打印三个环境变量设置。

```sh
set -eu
backup_dir=/absolute/path/to/backup
restore_id=$(date +%Y%m%d-%H%M%S)-$$
test -f "$backup_dir/panel.env"
for archive_name in docker_signer-data docker_mihomo-data docker_signer-logs; do
    docker run --rm --network none \
        --mount "type=bind,src=$backup_dir,dst=/backup,readonly" \
        alpine:3.22.2 tar -tf "/backup/$archive_name.tar" >/dev/null
done

if [ -f docker/.env ]; then
    cp -p docker/.env "docker/.env.before-restore-$restore_id"
fi
if docker container inspect tg-signer >/dev/null 2>&1; then
    docker stop -t 120 tg-signer
fi
cp "$backup_dir/panel.env" docker/.env
chmod 600 docker/.env

for mapping in \
    docker_signer-data:TG_SIGNER_DATA_VOLUME \
    docker_mihomo-data:TG_SIGNER_MIHOMO_VOLUME \
    docker_signer-logs:TG_SIGNER_LOGS_VOLUME; do
    archive_name=${mapping%%:*}
    env_name=${mapping#*:}
    restored_volume="$archive_name-restore-$restore_id"
    if docker volume inspect "$restored_volume" >/dev/null 2>&1; then
        printf 'Restore volume already exists %s\n' "$restored_volume" >&2
        exit 1
    fi
    docker volume create "$restored_volume" >/dev/null
    docker run --rm --network none \
        --mount "type=volume,src=$restored_volume,dst=/restore" \
        --mount "type=bind,src=$backup_dir,dst=/backup,readonly" \
        alpine:3.22.2 tar -C /restore -xpf "/backup/$archive_name.tar"
    printf '%s=%s\n' "$env_name" "$restored_volume"
done
```

编辑 `docker/.env`，将输出的三个设置写入对应变量，已有同名设置时修改其值。核对网页监听地址和端口后重新启动。

```sh
sh docker/deploy.sh start
sh docker/deploy.sh status
```

确认账号、任务、记录和代理节点已恢复。已经在网页修改过密码的部署继续使用备份中的面板密码。恢复写入本次新建的三个卷，原有卷仍可供回退使用。保留备份与恢复前的 `.env`，待验证完成后再按自己的保留计划处理。

## 从多容器版本迁移

1. 保存原 Compose 文件、`docker/.env` 和原镜像，记录实际容器名与数据卷名。
2. 等待任务执行结束，依次停止旧调度、网页和代理。原容器名若为 `tg-signer-scheduler`、`tg-signer-webui`、`tg-signer-proxy`，可执行下方停止命令。
3. 按备份章节设置备份目录并复制 `.env`，使用其中 `for volume_name` 到 `done` 的卷导出部分，为三个已停止的卷生成 tar 备份。然后继续下一步。
4. 使用本仓库的一体容器配置，确认 `.env` 指向原有的三个卷，执行 `sh docker/deploy.sh start`。
5. 检查网页、账号、代理及每个任务的下次时间，确认新容器状态为 `healthy` 后删除旧容器。

```sh
# 名称以自己的旧部署为准
# 先停止调度，再停止网页和代理
docker stop -t 120 tg-signer-scheduler
docker stop -t 120 tg-signer-webui
docker stop -t 120 tg-signer-proxy
```

完成备份并启动一体容器，确认其健康状态后，再执行清理命令。

```sh
docker rm tg-signer-scheduler tg-signer-webui tg-signer-proxy tg-signer-init
```

较早的部署可能使用 `docker-hourly-1`、`docker-webui-1`、`docker-mihomo-1`、`docker-proxy-init-1`，请按实际名称调整。迁移时保持旧调度停止，让同一份账号会话只被新调度使用。回退时先停止新容器，再恢复原 Compose 和旧容器。

## NAS 和 Compose 管理界面

通过 NAS 的 SSH 终端执行首次部署步骤即可。使用 Compose 管理界面时，保留完整仓库目录结构，Compose 文件选择 `docker/compose.proxy.yml`，构建目录使用仓库根目录，环境文件选择 `docker/.env`，并先创建三个外部卷。`build.context` 的 `..` 相对于 Compose 文件所在的 `docker` 目录解析。

网页对外端口使用 `TG_SIGNER_WEB_PORT`，容器内端口保持 `8080`。项目中会显示一个容器，三个持久化卷分别保存数据、代理缓存和日志。

## 常见问题

- 浏览器连接失败时，检查容器状态、`TG_SIGNER_BIND_HOST`、端口映射与服务器防火墙。修改 `.env` 后执行 `sh docker/deploy.sh start` 应用配置。
- 端口被占用时，修改 `TG_SIGNER_WEB_PORT` 为其他空闲端口，再重新启动。
- 构建下载失败时，先确认服务器可以访问 Docker 镜像仓库和 Python 包源，再重新执行启动命令。
- 网页正常但账号登录失败时，先在代理页核对节点、连接设置和验证码，再查看容器日志。
- 任务未到执行时间时，核对北京时间、任务模式及每个账号的下次时间。暂停任务需要在网页恢复。
- 账号提示未授权或会话过期时，暂停相关任务，重新登录账号，再恢复任务。

## 许可证与来源

本分支以 GPL-3.0-only 分发。上游 `Amchii/tg-signer` 的 BSD-3-Clause 版权与许可条款继续保留，打包的 Mihomo 使用 GPLv3。许可证、第三方来源和源码获取说明随仓库提供。

[GPLv3 许可证](../LICENSE) · [第三方声明](../THIRD_PARTY_NOTICES.md)
