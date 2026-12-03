# -*- coding: UTF-8 -*-
import socket
import ssl
import time
import traceback
from urllib.parse import urlparse
import requests
from setting import *

SENDER = 'cert_monitor'
MESSAGE_USER_API = 'http://127.0.0.1:21090/message_user'

def parse_target(url=LINE_HOST):
    parsed = urlparse(url)
    return parsed.hostname, parsed.port or 443

def get_cert_remaining_days(host, port, timeout=10):
    '''
    Do a verified TLS handshake and return remaining days of the served cert.
    Raise ssl.SSLError / ssl.CertificateError when cert is invalid (expired, hostname mismatch...)
    Raise OSError when can not connect
    '''
    context = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with context.wrap_socket(sock, server_hostname=host) as ssock:
            cert = ssock.getpeercert()
    expireTime = ssl.cert_time_to_seconds(cert['notAfter'])
    return (expireTime - time.time()) / 86400

def check_cert(retry=3, retryDelay=30):
    '''
    return (status, text)
        status: 'ok' | 'cert_error' | 'connect_error'
    '''
    host, port = parse_target()
    error = None
    for count in range(retry):
        if count > 0:
            time.sleep(retryDelay)
        try:
            days = get_cert_remaining_days(host, port)
        except Exception as e:
            error = e
            print('[WARN] cert_monitor check failed ({0}/{1}): {2!r}'.format(count + 1, retry, e))
            continue
        return 'ok', '[SSL] {0}:{1} 的憑證正常，剩餘 {2:.1f} 天'.format(host, port, days)
    if isinstance(error, (ssl.SSLError, ssl.CertificateError)):
        return 'cert_error', '[SSL] {0}:{1} 的憑證驗證失敗（可能已過期）!\n原因: {2}'.format(host, port, error)
    return 'connect_error', '[SSL] {0}:{1} 打不通!\n原因: {2!r}'.format(host, port, error)

def notify(text):
    resp = requests.post(MESSAGE_USER_API,
        json={'sender': SENDER, 'user': 'me', 'message': text},
        timeout=10
    )
    resp.raise_for_status()

def monitor_thread(startDelay=60):
    # wait for discord client and flask servers to be ready
    time.sleep(startDelay)
    while True:
        try:
            status, text = check_cert()
            print('[INFO] cert_monitor -> {0}: {1}'.format(status, text))
            if status != 'ok':
                notify(text)
        except:
            traceback.print_exc()
        time.sleep(CERT_CHECK_INTERVAL)
