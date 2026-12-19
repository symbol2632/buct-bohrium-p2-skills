-- 数据库-模拟.sql：SQLite 文本 dump（说明用法用，模拟数据，非正式案例答案）
-- 自测方式（纯标准库，不进提交包）：
--   python -c "import sqlite3; con=sqlite3.connect('临时.db'); con.executescript(open('示例输入/数据库-模拟.sql',encoding='utf-8').read()); con.close()"
--   python experiment_judge.py 临时.db --sqlite --table 实验数据 --group-col 组别 --value-col 保持率 --unit "保持率 %" --auto --json result-sqlite.json
-- 正式案例中 .db 由平台提供；字段口径不明（单位/类型）时先看脚本打印的字段口径报告，再向使用者确认，不要硬算。
PRAGMA encoding = 'UTF-8';
CREATE TABLE 实验数据 (
  样品编号 TEXT,
  组别     TEXT,
  保持率   REAL,
  单位     TEXT DEFAULT '%'
);
INSERT INTO 实验数据 (样品编号, 组别, 保持率) VALUES
 ('A1','涂层A',91.2),('A2','涂层A',92.5),('A3','涂层A',89.8),('A4','涂层A',90.6),
 ('A5','涂层A',93.1),('A6','涂层A',88.9),('A7','涂层A',91.8),('A8','涂层A',90.3),
 ('B1','涂层B',93.5),('B2','涂层B',94.8),('B3','涂层B',92.1),('B4','涂层B',95.2),
 ('B5','涂层B',93.8),('B6','涂层B',91.9),('B7','涂层B',94.4),('B8','涂层B',93.0);
CREATE TABLE 空表示例 (备注 TEXT);
