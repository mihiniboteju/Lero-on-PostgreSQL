# Postgresql conf (isolated Lero baseline instance)
PORT = 5433
HOST = "localhost"
USER = "lero"
PASSWORD = ""
DB = "job"
CONNECTION_STR = "dbname=" + DB + " user=" + USER + " host=" + HOST + " port=" + str(PORT)
TIMEOUT = 30000000
# [important] the data directory of the isolated Postgres instance
PG_DB_PATH = "/home/mini/bao/mihini/lero-runtime/data"

# Rap conf (No modification is required by default)
LERO_SERVER_PORT = 14567
LERO_SERVER_HOST = "localhost"
LERO_SERVER_PATH = "../"
LERO_DUMP_CARD_FILE = "/home/mini/bao/mihini/Lero-on-PostgreSQL/experiments/lero-baseline/runs/20261224-01/analysis/dump_card_with_score.txt"

# Test conf (No modification is required by default)
LOG_PATH = "/home/mini/bao/mihini/Lero-on-PostgreSQL/experiments/lero-baseline/runs/20261224-01/logs/query_latency"
SEP = "#####"
