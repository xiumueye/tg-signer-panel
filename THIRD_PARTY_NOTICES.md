# 第三方软件与许可证说明

本文件适用于 xiumueye/tg-signer-panel，更新日期为 2026-12-17。这个分支在 tg-signer 的基础上加入了界面优化、账号管理、任务调度、代理管理和单容器部署功能。分支整体及本分支原创修改使用 GNU General Public License version 3 only，SPDX 标识为 `GPL-3.0-only`。完整条款见根目录的 LICENSE。[本分支](https://github.com/xiumueye/tg-signer-panel) [GPLv3 全文](LICENSE)

Copyright (c) 2026 xiumueye，适用于本分支原创贡献及修改部分。原项目和第三方组件保留各自的版权与许可证，下面的说明保留其来源和许可条件。

## tg-signer 上游

Copyright (c) 2023, Amchii

上游 tg-signer 使用 BSD 3-Clause License。本仓库保留上游原始版权声明、许可条件和免责声明。BSD 许可原文保存在 LICENSES/BSD-3-Clause-tg-signer.txt，随源码、Python 包和本分支镜像构建一并提供。上游作者和贡献者的名称不得在未经许可的情况下用于背书或推广衍生产品。[上游仓库](https://github.com/amchii/tg-signer) [保留的 BSD 3-Clause 许可](LICENSES/BSD-3-Clause-tg-signer.txt)

本次发布对照了公开上游提交 80b2cd83c94098ebb1a12b9972ce82132879e7e3，用于识别需要标注的新增和修改源码。该提交是对照参考，不能据此认定它是本地源码的精确历史分叉点。[上游对照参考](https://github.com/amchii/tg-signer/tree/80b2cd83c94098ebb1a12b9972ce82132879e7e3)

2026-12-17 的分支修改包括以下内容。

- 优化网页导航、任务列表、编辑表单和手机布局。
- 增加多账号登录与任务账号选择、面板密码管理。
- 增加统一后台调度、任务暂停恢复、执行控制及记录展示。
- 增加订阅导入、节点选择和 Mihomo 代理管理。
- 增加初始化、网页、调度和代理的单容器运行管理、健康检查及部署教程。
- 增加或调整相应的离线回归测试和构建配置。

新增和修改的 Python、Shell 文件带有 2026-12-17 的分支修改通知。原上游代码继续保留 BSD 3-Clause 许可条件，本分支以 GPLv3 发布包含这些代码的衍生作品。

## Mihomo

单容器 Dockerfile 从 metacubex/mihomo:v1.19.34 复制 Mihomo 可执行文件。Mihomo 由 MetaCubeX、Clash 及其贡献者开发，遵循 GNU GPL version 3。完整许可文本保存在 LICENSES/Mihomo-GPL-3.0.txt。上游源文件中的版权声明及其依赖的许可证仍然适用。[Mihomo 上游](https://github.com/MetaCubeX/mihomo) [Mihomo 许可文本](LICENSES/Mihomo-GPL-3.0.txt)

本分支引用的 v1.19.34 标签对应提交 0455d0d28c4526937380505153e65a843d8612e8，核验日期为 2026-12-17。对应源代码可以从该提交的源树或压缩包获取。[对应源码](https://github.com/MetaCubeX/mihomo/tree/0455d0d28c4526937380505153e65a843d8612e8) [对应源码压缩包](https://github.com/MetaCubeX/mihomo/archive/0455d0d28c4526937380505153e65a843d8612e8.tar.gz)

Mihomo 的构建入口包括该提交中的 Makefile、go.mod、go.sum 和 Dockerfile。Makefile 包含平台构建目标，Dockerfile 将生成的可执行文件打包进镜像。构建本分支单容器的入口是 docker/Container.Dockerfile，启动与初始化由 docker/run_container.py 和 docker/init_data.py 完成。[Mihomo Makefile](https://github.com/MetaCubeX/mihomo/blob/0455d0d28c4526937380505153e65a843d8612e8/Makefile) [Mihomo Dockerfile](https://github.com/MetaCubeX/mihomo/blob/0455d0d28c4526937380505153e65a843d8612e8/Dockerfile) [本分支构建入口](docker/Container.Dockerfile)

## Python 依赖及其他组件

Python 依赖通过包管理器安装，各自保留独立许可证。主要依赖及其来源列于下表。依赖还可能包含传递依赖、前端资源和独立版权声明，分发时应同时保留安装包中的许可文件、版权通知和适用的源码访问方式。

| 组件 | 许可证 | 上游来源 |
| --- | --- | --- |
| Kurigram 及其 Pyrogram 来源代码 | LGPL-3.0-or-later | https://github.com/KurimuzonAkuma/kurigram |
| NiceGUI | MIT | https://github.com/zauberzeug/nicegui |
| Pydantic | MIT | https://github.com/pydantic/pydantic |
| Click | BSD-3-Clause | https://github.com/pallets/click |
| HTTPX | BSD-3-Clause | https://github.com/encode/httpx |
| OpenAI Python library | Apache-2.0 | https://github.com/openai/openai-python |
| croniter | MIT | https://github.com/pallets-eco/croniter |
| json_repair | MIT | https://github.com/mangiucugna/json_repair |
| typing_extensions | PSF-2.0 | https://github.com/python/typing_extensions |

上表用于说明主要依赖的来源。分发者还需核对实际使用的版本、可选依赖、基础镜像和传递依赖的许可文件。Python 与 Linux 基础镜像中的组件遵守各自的许可证。

## 源码与二进制分发

本次 GitHub 发布提供本分支源码及构建、安装和运行说明。GPLv3 允许使用、修改和再分发，同时要求分发者遵守许可证中的版权通知、许可文本、修改标识和完整对应源码等条件。[GPLv3 条款](LICENSE)

分发本分支的修改版本时，应保留适用的版权、许可与免责条款，为修改文件提供显著的修改说明和日期，并按 GPLv3 的适用条件提供对应版本的源码。

分发可执行文件、Python 二进制包或 Docker 镜像时，应按 GPLv3 第 6 条选择适用的方式，提供或提供获取完整对应源码的途径。对应源码应覆盖实际分发版本所需的源代码，以及构建、安装和运行所需的脚本与说明。若镜像包含 Mihomo 或其他要求提供源码的组件，应同时履行这些组件的许可义务。源码地址需要对应实际分发的版本，源码内容发生修改时也需要包含相应修改。

本仓库保留的上游链接和版本信息帮助定位源码。将来发布镜像或其他二进制产物时，发布者应核对产物与源码版本，并保持符合所选分发方式的源码可获得性。软件依照适用许可证按原样提供，完整免责声明见各许可证文本。
