import os
import sys
import json
import hashlib
import requests
import datetime


def get_start_of_day_unix_timestamp():
    # 获取当前时间（系统默认时区为 UTC）
    current_time_utc = datetime.datetime.utcnow()

    # 将系统时间转换为 UTC+8 时区的时间
    utc_offset = datetime.timedelta(hours=8)  # UTC+8 时区的时间偏移量
    current_time_utc_plus_eight = current_time_utc + utc_offset

    # 获取当天的开始时间（零点时间）
    start_of_day = datetime.datetime(year=current_time_utc_plus_eight.year,
                                    month=current_time_utc_plus_eight.month,
                                    day=current_time_utc_plus_eight.day,
                                    hour=0, minute=0, second=0)

    # 转换为 Unix 时间戳
    tz = datetime.timezone(utc_offset)
    start_of_day = start_of_day.replace(tzinfo=tz)
    start_of_day_unix_timestamp = int(start_of_day.timestamp())

    return start_of_day_unix_timestamp

def timestamp_to_datetime(timestamp):
    utc_offset = datetime.timedelta(hours=8)
    tz = datetime.timezone(utc_offset)
    convertedDateTime = datetime.datetime.fromtimestamp(timestamp, tz=tz)
    return convertedDateTime

def get_current_datetime():
    # 获取当前时间（系统默认时区为 UTC）
    current_time_utc = datetime.datetime.utcnow()

    # 将系统时间转换为 UTC+8 时区的时间
    utc_offset = datetime.timedelta(hours=8)  # UTC+8 时区的时间偏移量
    current_time_utc_plus_eight = current_time_utc + utc_offset
    tz = datetime.timezone(utc_offset)
    current_time_utc_plus_eight = current_time_utc_plus_eight.replace(tzinfo=tz)

    return current_time_utc_plus_eight

def check_hours_difference(startDate, endDate, hours=9):
    print("[DEBUG] check_hours_difference")
    print(startDate)
    print(endDate)
    # 计算时间差
    timeDifference = endDate - startDate

    # 定义一个N小时的时间间隔
    timeThreshold = datetime.timedelta(hours=hours)

    # 检查时间差是否超过N小时
    if timeDifference > timeThreshold:
        return True
    else:
        return False


# ---------------------------------------------------------------------------
# 104 登入憑證（三層）
#   1. ory_hydra_session (boidc.104.com.tw)  SSO 登入狀態，登入後固定 30 天，可重建下面兩層
#   2. connect.sid       (pro.104.com.tw)    用來換發第 3 層
#   3. hrm.connect.sid   (pro.104.com.tw)    psc2 API 實際驗證的 session（約 24 小時失效）
#   PID / CID 是固定識別碼，第 2、3 層都要一起帶
#
# 腳本只需要 ory_hydra_session；其餘 cookie 會存在快取檔給下一輪使用，
# 快取檔遺失或失效時會自動用 ory_hydra_session 重建。
# ---------------------------------------------------------------------------
PRO_HOST = 'pro.104.com.tw'
OIDC_HOST = 'boidc.104.com.tw'
PRO_URL = 'https://' + PRO_HOST
CACHE_COOKIE_NAMES = ['PID', 'CID', 'connect.sid', 'hrm.connect.sid']
USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
JSON_HEADERS = {
    'accept': 'application/json',
    'content-type': 'application/json;charset=UTF-8',
    'referer': PRO_URL + '/psc2',
    'x-requested-with': 'XMLHttpRequest'
}
HTML_HEADERS = {
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
}
REQUEST_TIMEOUT = 30


def get_cache_path():
    # 優先用環境變數 CLOCKIN_CACHE；Jenkins 內預設放在 jenkins home（build 容器有掛載，可跨 build 保留）
    path = os.environ.get('CLOCKIN_CACHE')
    if path:
        return path
    for key in ('JENKINS_HOME', 'HUDSON_HOME'):
        if os.environ.get(key):
            return os.path.join(os.environ[key], '104_clockin', 'cookies.json')
    return os.path.join(os.path.expanduser('~'), '.104_clockin', 'cookies.json')


def fingerprint(hydraSession):
    # 用來判斷快取是不是同一次登入產生的，不保存 ory_hydra_session 本身
    return hashlib.sha256(hydraSession.encode('utf-8')).hexdigest()[:16]


def load_cache(session, cachePath, hydraSession):
    try:
        with open(cachePath, 'r') as f:
            cache = json.load(f)
    except (IOError, OSError, ValueError):
        print("[AUTH] no usable cache file: " + cachePath)
        return False
    if cache.get('fingerprint') != fingerprint(hydraSession):
        print("[AUTH] cache belongs to another ory_hydra_session, ignore it")
        return False
    for name, value in cache.get('cookies', {}).items():
        if name in CACHE_COOKIE_NAMES and value:
            session.cookies.set(name, value, domain=PRO_HOST, path='/')
    print("[AUTH] cache loaded: " + cachePath)
    return True


def save_cache(session, cachePath, hydraSession):
    cookies = {}
    for name in CACHE_COOKIE_NAMES:
        value = session.cookies.get(name, domain=PRO_HOST, path='/')
        if value:
            cookies[name] = value
    data = {
        'fingerprint': fingerprint(hydraSession),
        'updatedAt': get_current_datetime().isoformat(),
        'cookies': cookies
    }
    cacheDir = os.path.dirname(cachePath)
    if cacheDir and not os.path.isdir(cacheDir):
        os.makedirs(cacheDir)
    tmpPath = cachePath + '.tmp'
    with open(tmpPath, 'w') as f:
        json.dump(data, f)
    os.chmod(tmpPath, 0o600)
    os.replace(tmpPath, cachePath)
    print("[AUTH] cache saved: " + cachePath)


def get_day_info(session, timestamp):
    resp = session.get(PRO_URL + '/psc2/api/home/newCalendar/day/info/{timestamp}'.format(
        timestamp=str(timestamp)
    ), headers=JSON_HEADERS, timeout=REQUEST_TIMEOUT)
    try:
        return resp.json()
    except ValueError:
        raise RuntimeError("Day Info Not JSON (HTTP {code})".format(code=resp.status_code))


def renew_hrm_session(session):
    # 第 3 層換發：用 PID + CID + connect.sid 換一顆新的 hrm.connect.sid
    if not session.cookies.get('connect.sid', domain=PRO_HOST, path='/'):
        return False
    try:
        session.cookies.clear(PRO_HOST, '/', 'hrm.connect.sid')
    except KeyError:
        pass
    resp = session.get(PRO_URL + '/hrm2/api/auth/signinFromC', params={
        'cid': '-', 'pid': '-', 'widget': 'psc'
    }, headers=dict(JSON_HEADERS, referer=PRO_URL + '/psc2/signin'), timeout=REQUEST_TIMEOUT)
    renewed = bool(session.cookies.get('hrm.connect.sid', domain=PRO_HOST, path='/'))
    print("[AUTH] signinFromC -> HTTP {code}, hrm.connect.sid renewed: {renewed}".format(
        code=resp.status_code, renewed=renewed
    ))
    return renewed


def sso_login(session, hydraSession):
    # 第 2 層重建：只帶 ory_hydra_session 走一次 OIDC 轉址，拿回 PID / CID / connect.sid
    session.cookies.clear()
    session.cookies.set('ory_hydra_session', hydraSession, domain=OIDC_HOST, path='/')
    resp = session.get(PRO_URL + '/oidc/login', params={
        'redirectURL': '/psc2'
    }, headers=HTML_HEADERS, timeout=REQUEST_TIMEOUT)
    finalUrl = resp.url.split('?')[0]
    print("[AUTH] SSO redirect x{count} -> {url}".format(count=len(resp.history), url=finalUrl))
    if not finalUrl.startswith(PRO_URL + '/'):
        # 被導到登入頁，代表 ory_hydra_session 已過期或無效
        raise RuntimeError("SSO Login Fail: ory_hydra_session expired or invalid, please login again and update it")
    if not session.cookies.get('connect.sid', domain=PRO_HOST, path='/'):
        raise RuntimeError("SSO Login Fail: connect.sid not issued")


def fetch_day_info_with_auth(session, timestamp, hydraSession, cachePath):
    # 依序嘗試：快取 -> 換發 hrm.connect.sid -> 用 ory_hydra_session 整個重建
    if load_cache(session, cachePath, hydraSession):
        respDayInfo = get_day_info(session, timestamp)
        if respDayInfo.get('code') == 200:
            print("[AUTH] cached session is valid")
            return respDayInfo
        print("[AUTH] cached session rejected: " + str(respDayInfo.get('message')))

        if renew_hrm_session(session):
            respDayInfo = get_day_info(session, timestamp)
            if respDayInfo.get('code') == 200:
                save_cache(session, cachePath, hydraSession)
                return respDayInfo
            print("[AUTH] renewed session rejected: " + str(respDayInfo.get('message')))

    sso_login(session, hydraSession)
    if not renew_hrm_session(session):
        raise RuntimeError("SSO Login Fail: hrm.connect.sid not issued")
    respDayInfo = get_day_info(session, timestamp)
    if respDayInfo.get('code') != 200:
        raise RuntimeError("Unauthorized After SSO Login: " + str(respDayInfo))
    save_cache(session, cachePath, hydraSession)
    return respDayInfo


if __name__ == '__main__':
    # 參數為 ory_hydra_session 的值（網域 boidc.104.com.tw，登入後 30 天有效）
    # 取得方式：登入 https://pro.104.com.tw/psc2 後，DevTools > Network 勾選 Preserve log，
    # 開啟 https://boidc.104.com.tw/ ，在第一筆 boidc 請求的 Request Cookies 找 ory_hydra_session
    hydraSession = sys.argv[1].strip()
    if hydraSession.startswith('ory_hydra_session='):
        hydraSession = hydraSession[len('ory_hydra_session='):]
    # 值是 base64，結尾的 "=" 只是補位；從 DevTools 複製時常會被去掉，這裡依長度自動補回
    hydraSession = hydraSession.strip().rstrip(';').rstrip('=')
    if not hydraSession or '=' in hydraSession or ' ' in hydraSession or len(hydraSession) % 4 == 1:
        raise RuntimeError("Argument Error: expect the value of ory_hydra_session only")
    hydraSession += '=' * (-len(hydraSession) % 4)
    cachePath = get_cache_path()

    # setup session for https://pro.104.com.tw/psc2/api
    print("Setup session....")
    session = requests.Session()
    session.headers.clear()
    session.headers.update({
        'user-agent': USER_AGENT
    })

    # response sample:
    # {
    #     "code": 200,
    #     "message": "OK",
    #     "data": [
    #         {
    #             "date": 1703001600000,
    #             "clockIn": {
    #                 "clockInCode": 4,
    #                 "start": 1703036344000,
    #                 "end": 1703070042000,
    #                 "times": [
    #                     {
    #                         "id": 889827015387616,
    #                         "time": 1703036344000,
    #                         "temperature": 0
    #                     },
    #                     {
    #                         "id": 738234117821936,
    #                         "time": 1703070042000,
    #                         "temperature": 0
    #                     }
    #                 ]
    #             },
    #             "events": [],
    #             "leave": []
    #         }
    #     ]
    # }

    # about clockInCode
    # 11: 異常（上班未打卡）
    # 4: 正常（上下班都打卡）
    # 3: 未比對
    # Empty: 未知異常？ 在換日時有可能發生

    # get today info
    print("Get Today Info....")
    todayTimestamp = get_start_of_day_unix_timestamp() * 1000
    respDayInfo = fetch_day_info_with_auth(session, todayTimestamp, hydraSession, cachePath)
    print('[DEBUG] show respDayInfo')
    print(respDayInfo)

    # check data is today
    todayData = None
    if respDayInfo['data'][0]['date'] == todayTimestamp:
        todayData = respDayInfo['data'][0]
    else:
        raise RuntimeError("Today Data Error")
    
    if not todayData['clockIn']:
        raise RuntimeError("ClockIn Data Empty")

    startDate = None
    if todayData['clockIn']['start']:
        startDate = timestamp_to_datetime(todayData['clockIn']['start'] / 1000)
    endDate = None
    if todayData['clockIn']['end']:
        endDate = timestamp_to_datetime(todayData['clockIn']['end'] / 1000)


    # check clockIn if NEED
    print("Check ClockIn If NEED....")
    doClockIn = False
    currentDate = get_current_datetime()

    if len(todayData['events']) > 0 or len(todayData['leave']) > 0:  # when dayoff
        print("[CHECK] on day-off")
    elif datetime.time(9, 30) <= currentDate.time() <= datetime.time(10, 0):  # 如果在 9:30 ~ 10:00 之間
        print("[CHECK] on day-start")
        if startDate is None:
            print("[CHECK] if startDate is None")
            doClockIn = True
    elif currentDate.time() >= datetime.time(18, 30):  # 如果在 18:30 之後
        print("[CHECK] on day-end")
        if startDate is None and endDate is None:
            print("[CHECK] if startDate is None and endDate is None")
            doClockIn = True
        elif startDate and endDate is None:
            print("[CHECK] elif startDate and endDate is None")
            if check_hours_difference(startDate, currentDate, hours=9):
                print("[CHECK] if check_hours_difference(startDate, currentDate, hours=9)")
                doClockIn = True
        elif startDate and endDate:
            print("[CHECK] elif startDate and endDate")
            if check_hours_difference(startDate, endDate, hours=9):
                print("[CHECK] if check_hours_difference(startDate, endDate, hours=9)")
            elif check_hours_difference(startDate, currentDate, hours=9):
                print("[CHECK] elif check_hours_difference(startDate, currentDate, hours=9)")
                doClockIn = True
                

    # response sample:
    # {
    #     "code": 200,
    #     "message": "OK",
    #     "data": {
    #         "isTemperatureOpen": false,
    #         "isEnable": false,
    #         "isRequiredReason": false,
    #         "overAttCardDataId": 238874091002883
    #     }
    # }
                
    # do clockIn
    if doClockIn:
        print("Do ClockIn....")
        respClockIn = session.post(PRO_URL + '/psc2/api/f0400/newClockin', headers=JSON_HEADERS, timeout=REQUEST_TIMEOUT).json()
        print('[DEBUG] show respClockIn')
        print(respClockIn)
        
        if respClockIn['message'] == 'OK':
            print("Do ClockIn Done")
        else:
            raise  RuntimeError("Do ClockIn Fail")
        
    else:
        print("Skip ClockIn")
    
