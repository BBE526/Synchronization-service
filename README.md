# 企业微信 A↔B 智能表同步服务

这是一个基于 `Python 3.12+` 的本地服务，提供：

- A/B 智能表双向同步
- 本地管理页
- 一键创建 A 表
- 一键创建 B 表并返回 `docid`、`sheet_id`
- A/B 独立字段模板与显式同步映射
- SQLite 持久化
- Windows 常驻运行友好

## 启动前准备

1. 复制 `.env.example` 为 `.env`，并填入企业微信配置。
2. 配置 B 表的 `docid` 与 `sheet_id`。如果你还没有正式 B 表，也可以先启动管理页，用“创建 B 表”按钮生成后再回填。
3. 在 Windows 上建议使用 `nssm` 或任务计划程序进行常驻启动。

## 本地运行

```powershell
python -m wecom_sync
```

默认会启动本地管理页：`http://127.0.0.1:8765/`

管理页支持：

- 创建 A 表
- 创建 B 表，并直接显示 `url`、`docid`、`sheet_id`
- 启用/暂停 A 表同步
- 手动触发一次同步

## 常用命令

```powershell
python -m wecom_sync
python -m wecom_sync serve --no-worker
python -m wecom_sync sync-once
```

## Windows 常驻运行

推荐使用 `NSSM` 注册为 Windows 服务。

安装示例：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-wecom-sync-service.ps1 `
  -NssmPath C:\nssm\nssm.exe `
  -PythonExe python `
  -AppDir "D:\wechat swap" `
  -DbPath "D:\wechat-data\wecom_sync.sqlite3" `
  -CorpId "你的CorpId" `
  -AppSecret "你的Secret" `
  -BDocId "你的B表DocId" `
  -BSheetId "你的B表SheetId"
```

移除示例：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\remove-wecom-sync-service.ps1 `
  -NssmPath C:\nssm\nssm.exe
```

## 测试

```powershell
python -m unittest discover -s tests -v
```

## 环境变量

- `WECOM_CORP_ID`：企业微信 CorpID
- `WECOM_APP_SECRET`：应用 Secret
- `WECOM_B_DOCID`：B 表文档 ID
- `WECOM_B_SHEET_ID`：B 表 sheet ID
- `WECOM_B_VIEW_ID`：可选，B 表视图 ID
- `WECOM_DEFAULT_SPACE_ID`：可选，新建文档所在空间
- `WECOM_DEFAULT_FATHER_ID`：可选，新建文档父目录
- `WECOM_DB_PATH`：SQLite 文件路径
- `WECOM_ADMIN_HOST`：管理页监听地址
- `WECOM_ADMIN_PORT`：管理页端口
- `WECOM_POLL_INTERVAL_SECONDS`：轮询间隔，默认 `30`
- `WECOM_ENDPOINT_OVERRIDES`：JSON，允许覆盖官方接口地址后缀

## 当前实现约束

- 只同步固定白名单字段
- A/B 后续新增列不会触发同步
- B → A 仅回写 `状态`、`主题`、`嘉立创回复`、`回复截图`、`嘉立创ONES`
- 创建 A 表后默认不启用同步，需要管理页手工启用
- 历史旧表不做兼容，新模板只约束后续新建的 A/B 表
