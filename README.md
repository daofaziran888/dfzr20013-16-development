# 婚庆策划执行平台

策划师、新人、供应商三方协作完成婚礼方案的提案设计、预算审核、流程编排和现场执行调度，确保每个环节按时落地。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/transport_dispatch.py  婚车批次换乘/发车/闸口专用接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/transport_dispatch.py  跨车批次换乘领域服务
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库（SQLite 持久化）与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 婚礼方案 | `proposal` | 方案书 | 婚礼主题、场地类型、宾客规模 |
| 场地面审 | `venue` | 场地记录 | 场地名称、可用档期、容纳人数 |
| 供应商报价 | `vendor_quote` | 报价单 | 供应商名称、服务品类、单价明细 |
| 流程彩排 | `runway` | 彩排记录 | 彩排日期、参与人员、环节时长 |
| 费用管控 | `cost_control` | 支出记录 | 费用项目、预算额度、实际支出 |
| 宾客名册 | `guest_list` | 宾客信息 | 宾客姓名、关系分类、席位安排 |
| 仪式流程 | `ceremony_flow` | 流程环节 | 环节名称、预定时间、负责人选 |
| 餐饮桌次 | `catering` | 宴席方案 | 菜单套餐、桌数安排、忌口清单 |
| 布置工程 | `decoration` | 布置方案 | 设计效果、材料清单、搭建日期 |
| 礼服试穿 | `dress_fitting` | 试穿记录 | 礼服款式、尺码修改、试穿日期 |
| 妆发造型 | `makeup` | 造型方案 | 化妆师、发型设计、试妆日期 |
| 摄影录像 | `photo_video` | 拍摄计划 | 摄影师、拍摄清单、取景地点 |
| 演出节目 | `entertainment` | 节目单 | 节目类型、表演时长、演员名单 |
| 婚车调度 | `transport` | 车辆安排 | 车辆型号、司机安排、接送路线 |
| 应急预案 | `emergency` | 应急方案 | 风险场景、备选方案、联系人 |
| 排期统筹 | `rehearsal_schedule` | 时间节点 | 任务名称、开始时间、截止时间 |
| 合同管理 | `contract` | 服务合同 | 签约方、服务内容、合同金额 |
| 善后收尾 | `post_wedding` | 收尾记录 | 归还事项、结算金额、完成日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 婚车调度 · 跨车批次换乘

通用工作台的「婚车调度」只维护车辆安排台账；多宾客、多车辆的批量换乘是独立领域事务，
领域逻辑集中在 `app/services/transport_dispatch.py`，前端工作台在
`frontend/src/views/TransportDispatch.vue`（导航「婚车批次换乘」，路由 `/transport-dispatch`）。

### 领域集合（随 `store.edit_many` 跨集合事务一起提交或回滚）

| 集合 | 含义 |
| --- | --- |
| `transport_vehicle` | 车辆：座位/行李容量、车辆状态（待发车/已出发/已抵达）与实时占用 |
| `transport_ride` | 待乘记录：每位宾客一条，状态 待乘/已登车/已抵达/未接到，安排版本随换乘递增 |
| `transport_transfer_batch` | 跨车批次换乘单：幂等批次号 + 逐人换车回执 |
| `transport_departure` | 出发记录：实际人员与实际时间，落单后不可变 |
| `schedule_gate` | 排期闸口：按乘车分组的实际抵达前置条件控制环节放行/挂起 |

### 关键规则

- 座位与行李一起核查：任一不足该宾客的回执即「未换成」，同一批次内已成功者滚动计入目标车占用。
- 换车只改车辆归属并递增安排版本，不改变宾客本身的登车状态；行李随人签出，安排历史留痕。
- 同批次号重复提交幂等：原样返回既有回执，每位宾客只确认一次。
- 已确认过换乘的记录补办时不会被覆盖；已出发车辆名单锁定，禁止再换车或重复发车。
- 发车前必须处理完待乘未到者：接走或标记未接到；未接到者可查询下一个有资格的车辆并补办改派。
- 排期闸口按换车/抵达回执刷新分组实际到达条件，未到齐时挂起并暂停依赖环节，到齐自动放行。

### 专用接口（前缀 `/api/transport-dispatch`）

- `GET /vehicles`、`GET /vehicles/{id}/readiness` 车辆容量与发车就绪核查
- `GET /rides`、`GET /rides/{id}/next-arrangement`、`POST /rides/{id}/reassign`
- `GET /transfer-batches`、`POST /transfer-batches` 批次换乘（幂等）
- `POST /vehicles/{id}/departure`、`POST /vehicles/{id}/arrival`
- `GET /gates`、`POST /gates/{id}/check` 排期抵达闸口

