#!/bin/zsh
# 使用与脚本同目录的自定义词库。端口被占用时，Python 会打开下一个可用端口。
cd -- "${0:A:h}" || exit 1
if [[ ! -f portrait_prompt.py ]]; then
  print '请把本文件放在 portrait_prompt.py 旁边再启动。'
  read -k 1 '?按任意键关闭'
  exit 1
fi
python3 -B -u ./portrait_prompt.py --host 127.0.0.1 --port 8766
if (( $? != 0 )); then
  read -k 1 '?启动失败，请查看上方错误。按任意键关闭'
fi
