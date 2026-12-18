# Docker 部署

完整安装、任务填写、备份恢复与多容器迁移步骤见部署教程。

[单容器部署教程](../docs/deployment.md)

## 部署这份面板版本

这份源码包含新版界面、手机抽屉菜单、账号登录弹窗和订阅选代理。初始化、Mihomo 代理、网页和签到调度在同一个 `tg-signer` 容器内运行。需要 Docker Engine 和 Docker Compose v2。下面命令均在项目根目录执行。

这份增强版从源码构建，单容器配置使用 `docker/Container.Dockerfile`。下文保留了上游镜像的通用使用说明。

### 首次启动

```sh
docker volume create docker_signer-data
docker volume create docker_mihomo-data
docker volume create docker_signer-logs
sh docker/deploy.sh start
cat docker/.env
```

脚本会首次生成随机面板授权码，保存在 `docker/.env`，以后启动和更新沿用它。默认访问 `http://127.0.0.1:8080`，使用文件里的 `TG_SIGNER_GUI_AUTHCODE` 登录面板。
登录后可在“设置 → 修改密码”更换面板密码。改密后使用新密码，原授权码失效；密码校验值保存在数据卷 `/data/panel-auth.json`，重启和更新保留，迁移时也需保留。

部署在服务器或 NAS 上时，先在 `docker/.env` 把 `TG_SIGNER_BIND_HOST` 改为 `0.0.0.0`，再执行 `sh docker/deploy.sh update`，然后访问服务器的 `8080` 端口。面板端口请仅对可信网络开放；公网访问建议经过 HTTPS 反向代理。

在网页里导入订阅、测速并应用节点，然后在“账号”中点登录按钮，完成 Telegram 验证码和可选的两步验证。首个默认账号名是 `my_account`，之后新增登录会使用未占用的名称。内置任务和新建任务使用同一套配置：都可指定一个或多个执行账号，或选择“全部已登录账号”；保存后自动生效，全部账号模式也包含以后新登录的账号。未保存账号选择时继续使用 `TG_ACCOUNT` 指定的原账号。

### 启用统一后台调度

内置任务首次使用前，先在 Telegram 中打开一次 `@chatuserfl_bot`，使历史消息里存在“立即签到”按钮；之后任务只点击按钮，不会每次发送 `/start`。容器启动时会一起启动后台调度，自动发现 `signs/` 下的全部签到任务，并按每个任务保存的账号范围和计划分别运行。内置任务默认两次尝试相隔 `3600 + 随机 60–120` 秒，任意任务都可改为每天定时、自定义 cron 或带随机延迟的周期间隔。新周期任务首次立即尝试，每天定时和 cron 任务首次等待下一次计划时间。重启后沿用持久化的下次执行时间。`sh docker/deploy.sh hourly` 保留为启动整个容器的兼容命令。

每个账号独立计算下次时间和保存签到结果；某个账号掉线不会中断其他账号，任务之间也使用独立状态、锁和暂停控制。任意任务的运行按钮只执行该任务中已到期、首次运行或失败待重试的账号，未到期账号保留原结果和计划。日志页可按任务、账号和结果筛选，每个账号保留最近 100 次执行历史。

服务器承担 Telegram 连接，手机不需要一直在线或开代理。容器设置了 `restart: unless-stopped`，可随 Docker 重启恢复。需要重新登录同一账号时，先在网页暂停相关任务，登录后再恢复。

```sh
# 停止整个容器，包括网页、代理和调度
sh docker/deploy.sh stop
# 重新启动
sh docker/deploy.sh start
```

`stop-hourly` 会提示改用网页暂停任务。容器内任一常驻服务异常退出时，管理进程会停止其余服务并退出，由 Docker 重启整套服务。

### 更新现有部署

把新包解压覆盖到原部署目录，保留原来的 `docker/.env`，然后执行：

```sh
sh docker/deploy.sh update
```

更新会重新构建最新源码并启动一体容器。默认继续挂载现有的 `docker_signer-data`、`docker_mihomo-data`、`docker_signer-logs` 三个外部数据卷，也可分别用 `TG_SIGNER_DATA_VOLUME`、`TG_SIGNER_MIHOMO_VOLUME`、`TG_SIGNER_LOGS_VOLUME` 指定已有卷名。更新保留账号会话、任务、记录和代理数据。

从原来的多容器版本迁移时，先停止旧调度、网页和代理，并备份这三个卷，再启动一体容器。确认网页和调度正常后删除旧容器，避免两个调度同时使用同一账号。

如果原来通过终端导出了 `TG_SIGNER_GUI_AUTHCODE`，首次使用脚本前把同一个值写入 `docker/.env`。更新上游 GHCR 镜像不会获得这份本地面板修改。

本包不包含本机账号、会话或订阅。已有 Docker 数据卷会直接沿用。新配置的容器内控制地址为 `http://127.0.0.1:9090`，SOCKS 主机为 `127.0.0.1`、端口 `7893`。旧配置中的 `mihomo` 主机名也会解析到同一容器。控制端口和代理端口仅供容器内部访问。

### 查看状态与日志

```sh
sh docker/deploy.sh status
sh docker/deploy.sh logs
```

`logs` 查看容器内各服务的输出，网页“日志”页可读签到日志文件。若提示会话未授权或过期，在网页暂停相关任务并重新登录。代理设置发生变化后，重启容器以读取配置：

```sh
docker compose --env-file docker/.env -f docker/compose.proxy.yml restart tg-signer
```

### 手动使用 Compose

脚本为以下命令保存授权码并处理容器启停，可继续直接使用 Compose：

```sh
docker compose --env-file docker/.env -f docker/compose.proxy.yml up -d --build
```

## 上游镜像与通用部署

Amchii 上游提供 CLI 镜像 `ghcr.io/amchii/tg-signer:<tag>` 和附带 WebUI 的 `ghcr.io/amchii/tg-signer:<tag>-webui`。上游项目的版本、发布记录和构建方法可在其仓库查看。

[Amchii/tg-signer](https://github.com/amchii/tg-signer)

需要通用命令行功能时，可以使用上游镜像。以下示例挂载独立的工作目录，在交互终端中查看帮助。

```sh
mkdir -p signer-workdir
docker run --rm -it \
  --mount type=bind,src="$PWD/signer-workdir",dst=/opt/tg-signer \
  ghcr.io/amchii/tg-signer:latest tg-signer --help
```

本仓库单容器增强面板使用 `compose.proxy.yml` 和 `Container.Dockerfile`。服务器上的网页、代理、会话及任务管理按上方教程操作。命令行工具的配置和自动化规则说明见项目文档。

[命令行使用说明](../README.md) · [自动化规则](../docs/automation_usage.md)