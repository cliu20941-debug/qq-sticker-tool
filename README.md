# QQ 表情包搜集 + 回复工具

本地零依赖 Python 工具，配合 Railway NapCat（OneBot 11）使用。不持有 token/密码，发送由调用方完成。

## 用法
```bash
# 搜集：把川发来的 OneBot 事件 JSON 里的表情包入库（图片下载去重、商城/超级表情存 ID）
python3 sticker_tool.py collect event.json --tags 开心,可爱

# 导入已有图片目录
python3 sticker_tool.py import-dir ~/workspace/qq-stickers --tags 可爱,cute

# 按心情挑一张，输出可直接用于 send_private_msg 的 message 段
python3 sticker_tool.py pick --mood 安慰
python3 sticker_tool.py pick --query 抱抱

# 把一条消息里的表情原样合成回复段（原生表情，不变空白文件）
python3 sticker_tool.py echo event.json

python3 sticker_tool.py list --tag 可爱
```

## 说明
- 商城表情有时伪装成 image 段（带 emoji_id），工具会还原为 mface，避免回发变空白。
- 图片上限 8MB，按 sha256 去重，存 `library/`，索引 `index.json`。
- 已导入现有 20 张可爱图片表情包。
- QQ 巡查回复时：先 `collect` 川新发的表情包入库，再按语境 `pick` 一张随引用回复一起发。
