import os

# DISCORD BOT
TOKEN = os.getenv('BOT_TOKEN', '***')
API_HOST = os.getenv('API_HOST', 'http://---.---.---.---:21090')
REDIS_HOST = os.getenv('REDIS_HOST', '172.17.0.1')
REDIS_AUTH = os.getenv('REDIS_AUTH', '***')
# ROBOT
FB_ACCOUNT = os.getenv('FB_ACCOUNT', 'ki***4@gmail.com')
FB_PASSWORD = os.getenv('FB_PASSWORD', '***')
FB_NAME = os.getenv('FB_NAME', '七波 シロネ')
FB_GROUP = os.getenv('FB_GROUP', '暫時不知道做什麼用的社團')
# LINE BOT
LINE_HOST = os.getenv('LINE_HOST', 'https://linebotfortsukumo.ddns.net:21190')
LINE_SECRET = os.getenv('LINE_SECRET', '***')
LINE_TOKEN = os.getenv('LINE_TOKEN', '***')
# SSL CERT MONITOR
CERT_CHECK_INTERVAL = int(os.getenv('CERT_CHECK_INTERVAL', '86400'))
