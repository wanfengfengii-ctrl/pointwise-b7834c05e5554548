# 社区影展双屏放映服务

媒体准备方交付画面号、所属屏和中缝亮度档值。场务定稿后，校样员从两侧初画起逐步看合计值。现场按已签发行出画，屏员可在回包失落时查询正式首执，散场员凭两侧账目复核实际放映。

## 运行

需要 Python 3.11。HTTP 服务绑定本机回环地址，场务台、左屏、右屏分别持有自己的 SQLite 库。无需安装依赖。

```sh
python3 -B check_project.py
python3 -B demo.py
```

`check_project.py` 是项目运行环境提供的完整回归入口。也可直接执行 `python3 -B -m unittest discover -s tests -t .`。样例启动三套实际 HTTP 服务并写入独立临时库，从登记走到结案，再重开场务台读取报告。需要保留库时，在项目目录执行 `python3 -B demo.py --state .demo-state`。同号同参重跑可复领原记录，已有身份异参时会保留原记录并以非零状态退出。

手动启动时，在项目目录的三个终端分别运行以下命令。

```sh
python3 -B -m show.service --db console.sqlite3 --port 8310 --left http://127.0.0.1:8311 --right http://127.0.0.1:8312
python3 -B -m screen.service --side left --db left.sqlite3 --port 8311 --console http://127.0.0.1:8310 --peer http://127.0.0.1:8312
python3 -B -m screen.service --side right --db right.sqlite3 --port 8312 --console http://127.0.0.1:8310 --peer http://127.0.0.1:8311
```

三个服务重复启动会保留已有画面、定稿、装载、实显和归档。换稿时先以新画面号登记档值，再保存新的 `revision_id`。相同画面号、修订号或发行号的有效异参提交返回 409，既有记录保持原样。

## 请求顺序

POST 请求采用 JSON 对象。开场和收场请求体为 `{}`。运行成功的业务请求返回 200，待办返回 202。路径中的编号按 URL 路径段编码。左右屏名称是 `left` 和 `right`。

| 顺序 | 服务与请求 | 输入及结果 |
| --- | --- | --- |
| 1 | 场务台 `POST /frames` | `frame_id`、`side`、`level`，返回固定画面记录。缺档、布尔值和小数返回 400。 |
| 2 | 场务台 `POST /drafts` | `draft_id`、`revision_id`、`initial`、`bounds` 和 `cuts`。`initial` 将两侧映射到画面号。`cuts` 是有序的 `{step_id, side, frame_id}` 数组。返回含画面快照的固定修订。 |
| 3 | 场务台 `GET /previews/{revision_id}` | 返回按位次排列的 `rows`、固定 `steps` 和 `first_violation`。未知修订返回 404。 |
| 4 | 场务台 `POST /releases` | `release_id`、`revision_id`。返回固定包及原校样结果。越界返回 422，并保留发行号可用。 |
| 5 | 场务台 `POST /shows/{show_id}/install` | `release_id`。返回 `readiness` 中的 `ready` 和 `missing`。一侧暂不可用时用原场原发行续装，异参改绑返回 409。 |
| 6 | 场务台 `POST /shows/{show_id}/open` | 读取两屏保存的装载确认，返回 `show_id` 和 `release_id`。未齐返回 202，装载身份有冲突返回 409。 |
| 7 | 归属屏 `POST /screens/{side}/fixed-steps` | `show_id`、`step_id`，非首步附 `previous_receipt`，取全局紧邻前步的原 JSON 首执。返回正式首执。 |
| 8 | 归属屏 `GET /screens/{side}/fixed-steps/{show_id}/{step_id}` | 只读该动作原执。已办步重投也会返回相同首执，未办查询返回 404。 |
| 9 | 场务台 `POST /shows/{show_id}/close` | 逐项核对正式首执后保存固定报告。证据欠缺返回 202 及 `missing`，已开场的节目可继续办理。 |
| 10 | 场务台 `GET /shows/{show_id}/report` | 以原场号读取固定报告。报告未归档时返回 404。 |

`GET /frames/{frame_id}`、`GET /drafts/{revision_id}` 和 `GET /releases/{release_id}` 可读回已保存的输入与发行。`GET /shows/{show_id}/phase` 返回 `bound`、`ready`、`open` 或 `closed`。`GET /screens/{side}/display/{show_id}` 可查本屏当前实显。屏端的 `packages` 路由和场务台的 `GET /shows/{show_id}/package` 供本机服务交接，屏端装载时会核对场务台已绑定的固定包。

草稿必须包含两侧初画和至少一个动作。画面引用缺失返回 404，错屏、倒置区间、缺初画、空清单或重复动作号返回 422。校样的区间端点均包含。位次 0 是初画，正式动作从 1 编号。每行动作只改变归属侧的档值，合计采用整数加法。`first_violation` 为首个越界位次，全程合规时为 `null`。

首步可直接办理。后续步在场务台已记开场后须交付紧邻前步的正式首执，屏端会从归属屏核验原件。前执缺失或暂不可核实时返回 202，错绑和未开场返回 409，未知动作返回 404。新实显与首执同次落库。同一原场原步重投优先领取已存首执。首执包括 `show_id`、`release_id`、`side`、`step_id`、`position`、`frame_id` 和 `level`。

报告的 `timeline` 从位次 0 开始。初画行的 `receipt` 为 `null`，后续行各带正式首执。两屏原件按归属采集，报告以固定业务位次重建档值。报告写入与结案同次提交，重复收场返回固定结果。

## 庭院场样例

`samples/courtyard.json` 提供完整请求数据。初画均为 5 档，许可闭区间为 9–11。依次左升至 6、左回到 5、右升至 6、右回到 5。起始与各步合计为 10、11、10、11、10。若把右升放在左升紧后，位次 2 为 6 加 6，校样标记位次 2，签发返回 422。

回归用独立临时库和真实本机 HTTP 验证旧修订复读、错屏引用、校样和签发、部分装载、开场错绑、缺证和错场前执、只读查执、失答后重开、实显事务回滚、欠步和欠证收场以及按固定业务位次归档。`demo.py` 输出主样例的校样实测值和重开后读回的完整散场报告。
