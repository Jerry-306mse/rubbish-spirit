"""用账号密码换 token。

站点的登录接口是 POST /api/auth/login，body 只要 {username, password}，
回来一个 access_token；之后请求带 Authorization: Bearer 就行。
开了两步验证的账号会先给一个 pending_token，得再拿 6 位码换一次。

密码落盘之前过一遍 Windows 的 DPAPI（CryptProtectData）：只有同一台机器、
同一个用户能解开，config.json 被拷走也读不出明文。非 Windows 上退化成
base64 并标明 "plain:"，只是不让它看起来像明文，不当加密用。
"""
from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 RubbishSpirit/0.1"
)
TIMEOUT = 20


class LoginError(RuntimeError):
    def __init__(self, message: str, status: int = 0, need_2fa: bool = False, pending: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.need_2fa = need_2fa
        self.pending = pending


# ---------------- DPAPI ----------------

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _blob(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte))), buf


def _free(ptr) -> None:
    try:
        ctypes.windll.kernel32.LocalFree(ptr)
    except Exception:
        pass


def protect(text: str) -> str:
    """明文 -> "dpapi:xxxx"。空串原样返回。"""
    if not text:
        return ""
    if sys.platform != "win32":
        return "plain:" + base64.b64encode(text.encode("utf-8")).decode()
    raw = text.encode("utf-8")
    blob_in, _keep = _blob(raw)
    blob_out = _Blob()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    )
    if not ok:
        raise LoginError("系统没能加密这段密码（DPAPI 失败）")
    try:
        out = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _free(blob_out.pbData)
    return "dpapi:" + base64.b64encode(out).decode()


def unprotect(stored: str) -> str:
    """把存下来的那串还原成明文；解不开就返回空，让上层当没存过。"""
    stored = (stored or "").strip()
    if not stored:
        return ""
    if stored.startswith("plain:"):
        try:
            return base64.b64decode(stored[6:]).decode("utf-8")
        except Exception:
            return ""
    if not stored.startswith("dpapi:"):
        return ""
    if sys.platform != "win32":
        return ""
    try:
        raw = base64.b64decode(stored[6:])
    except Exception:
        return ""
    blob_in, _keep = _blob(raw)
    blob_out = _Blob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    )
    if not ok:
        return ""
    try:
        out = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _free(blob_out.pbData)
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return ""


# ---------------- 登录 ----------------

def _post(url: str, payload: dict) -> tuple[int, dict]:
    try:
        resp = requests.post(
            url,
            json=payload,
            headers={"User-Agent": UA, "Accept": "application/json"},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise LoginError("连不上站点：" + str(exc)[:90]) from exc
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return resp.status_code, data


def _as_user(data: dict) -> dict:
    roles = data.get("roles") or []
    return {
        "id": data.get("user_id"),
        "username": data.get("username") or "",
        "is_admin": bool(data.get("is_admin")),
        "roles": roles if isinstance(roles, list) else [],
    }


def _finish(status: int, data: dict, what: str = "登录") -> dict:
    token = data.get("access_token") or ""
    if status == 200 and token:
        return {"token": token, "user": _as_user(data)}
    if status == 200 and (data.get("requires_2fa") or data.get("pending_token")):
        raise LoginError("这个账号开了两步验证", 200, True, data.get("pending_token") or "")
    detail = str(data.get("detail") or "").strip()
    if status == 401:
        raise LoginError("用户名或密码不对" + (f"（{detail}）" if detail else ""), 401)
    if status == 403:
        raise LoginError("这个账号被限制了登录" + (f"（{detail}）" if detail else ""), 403)
    if status == 429:
        raise LoginError("试太多次了，过几分钟再来", 429)
    if status == 422:
        raise LoginError("格式没通过校验，检查一下账号有没有写全", 422)
    raise LoginError(f"{what}失败（HTTP {status}）" + (f"：{detail}" if detail else ""), status)


def login(base_url: str, username: str, password: str) -> dict:
    """账号密码 -> {"token", "user"}；要两步验证就抛 need_2fa 的 LoginError。"""
    username = (username or "").strip()
    if not username or not password:
        raise LoginError("账号和密码都得填")
    url = base_url.rstrip("/") + "/api/auth/login"
    status, data = _post(url, {"username": username, "password": password})
    return _finish(status, data)


def verify_2fa(base_url: str, pending: str, code: str) -> dict:
    code = (code or "").strip()
    if not pending or not code:
        raise LoginError("两步验证码没填")
    url = base_url.rstrip("/") + "/api/auth/login/2fa"
    status, data = _post(url, {"pending_token": pending, "code": code})
    return _finish(status, data, "两步验证")


def request_email_code(base_url: str, email: str) -> dict:
    """往注册邮箱发一个 6 位验证码，10 分钟内有效。"""
    email = (email or "").strip()
    if not email:
        raise LoginError("邮箱得填一下")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise LoginError("邮箱看着不太对，检查一下再填")
    url = base_url.rstrip("/") + "/api/auth/email-code/request"
    status, data = _post(url, {"email": email})
    if status == 200:
        return {"ok": True, "email": email}
    detail = str(data.get("detail") or "").strip()
    if status == 429:
        raise LoginError("发得太勤了，过一分钟再要", 429)
    if status == 422:
        raise LoginError("这个邮箱站点不认" + (f"（{detail}）" if detail else ""), 422)
    raise LoginError("验证码没发出去（HTTP " + str(status) + "）" + (f"：{detail}" if detail else ""), status)


def login_with_code(base_url: str, email: str, code: str) -> dict:
    """邮箱 + 6 位码 -> {"token", "user"}。"""
    email = (email or "").strip()
    code = (code or "").strip()
    if not email or not code:
        raise LoginError("邮箱和验证码都得填")
    url = base_url.rstrip("/") + "/api/auth/email-code/verify"
    status, data = _post(url, {"email": email, "code": code})
    if status == 401:
        raise LoginError("验证码不对或者过期了，重新要一个", 401)
    if status == 429:
        raise LoginError("试太多次了，歇几分钟再来", 429)
    if status == 422:
        raise LoginError("邮箱格式没通过校验", 422)
    return _finish(status, data, "验证码登录")


def whoami(base_url: str, token: str) -> dict:
    if not token:
        return {}
    try:
        resp = requests.get(
            base_url.rstrip("/") + "/api/auth/me",
            headers={"User-Agent": UA, "Authorization": f"Bearer {token}"},
            timeout=15,
        )
    except requests.RequestException:
        return {}
    if resp.status_code != 200:
        return {}
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}