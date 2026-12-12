"""关注清单：论文、股票、资讯。

每天早上跑一遍，把"有没有新东西"捞回来，交给 spirit.py 变成一句话。

数据源都挑的不要 key、不要登录的：
- 论文：arXiv（英文词最准）+ Crossref（什么语言的刊都收，带 ISSN 过滤）
- 股票：腾讯行情（秒回）+ 必应搜索（近一天的新闻）
- 资讯：必应搜索，限定最近 24 小时
任何一个源挂了都只是少一条，不影响别的。
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
from datetime import datetime, timedelta

import requests

from .rubbish_api import parse_rss

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
MAILTO = "spirit@rubbish.local"  # Crossref 带上它配额宽松很多

# 期刊名 -> ISSN。多选时用逗号拼起来给 Crossref，等于 OR。
JOURNALS: dict[str, str] = {
    "Nature": "0028-0836",
    "Science": "0036-8075",
    "Cell": "0092-8674",
    "Nature Energy": "2058-7546",
    "Nature Materials": "1476-1122",
    "Nature Nanotechnology": "1748-3387",
    "JACS": "0002-7863",
    "Advanced Materials": "0935-9648",
    "Nature Communications": "2041-1723",
    "PNAS": "0027-8424",
}

# 设置面板上给用户勾的几个（顺序即展示顺序，前端也按这个顺序排）
JOURNAL_CHOICES = [
    "arXiv",
    "Nature",
    "Science",
    "Cell",
    "Nature Energy",
    "Nature Materials",
    "Nature Nanotechnology",
    "Nature Communications",
    "PNAS",
    "JACS",
    "Advanced Materials",
]

# 官网域名 -> 刊名，用户直接粘网址也认
JOURNAL_HOSTS = {
    "arxiv.org": "arXiv",
    "nature.com": "Nature",
    "science.org": "Science",
    "sciencemag.org": "Science",
    "cell.com": "Cell",
    "pubs.acs.org": "JACS",
    "pubs.rsc.org": "",
    "onlinelibrary.wiley.com": "Advanced Materials",
    "sciencedirect.com": "",
    "ncbi.nlm.nih.gov": "",
}

ISSN_RE = re.compile(r"^(\d{4})-(\d{3}[\dXx])$")


def resolve_journal(text: str) -> str:
    """把用户写的'Nature'、'nature.com'、'0028-0836' 统一成一个刊名或 ISSN。"""
    t = (text or "").strip()
    if not t:
        return ""
    low = t.lower().strip()
    if low in ("arxiv", "arxiv.org", "arxiv.com"):
        return "arXiv"
    m = ISSN_RE.match(t)
    if m:
        return f"{m.group(1)}-{m.group(2).upper()}"
    for host, name in JOURNAL_HOSTS.items():
        if host in low:
            return name
    for name in JOURNALS:
        if name.lower() == low:
            return name
    for name in JOURNALS:
        if name.lower() in low or low in name.lower():
            return name
    return ""


ORCID_RE = re.compile(r"\b(\d{4}-\d{4}-\d{4}-\d{3}[\dXx])\b")


def _split_author(q: str) -> tuple[str, str, str]:
    """作者写法：'颜宁' / '颜宁@清华大学' / '0000-0002-1825-0097'。
    返回 (名字或ORCID, 单位, 类型)。"""
    m = ORCID_RE.search(q)
    if m:
        return m.group(1), "", "orcid"
    for sep in ("@", "＠"):
        if sep in q:
            name, _, affil = q.partition(sep)
            return name.strip(), affil.strip(), "name"
    return q.strip(), "", "name"


_SESSION = requests.Session()


def _get(url: str, timeout: int = 20, headers: dict | None = None, encoding: str | None = None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    # 复用连接，首次 TLS 握手慢的站点第二次就快了
    resp = _SESSION.get(url, headers=h, timeout=(15, timeout))
    resp.raise_for_status()
    if encoding:
        resp.encoding = encoding
    return resp


# ---------------- 论文 ----------------

def _names_hit(q: str, names: list[str]) -> bool:
    """q 和 arXiv 那串作者名对一下：姓要对上，有名字的话首字母也要对上。"""
    words = [w for w in re.split(r"[\s,.]+", q.strip()) if w]
    if not words or not names:
        return False
    family = words[-1].lower()
    initial = re.sub(r"[^a-z]", "", words[0].lower())[:1] if len(words) > 1 else ""
    for nm in names:
        toks = [t.lower() for t in re.split(r"[\s,.]+", nm.strip()) if t]
        if not any(t == family or family in t for t in toks):
            continue
        if not initial:
            return True
        if any(t.startswith(initial) for t in toks if family not in t):
            return True
    return False


def _arxiv(q: str, is_author: bool, limit: int = 4) -> list[dict]:
    """arXiv 只认拉丁字母，中文词直接放过（交给 Crossref）。"""
    if not re.search(r"[A-Za-z]", q):
        return []
    term = f'au:"{q}"' if is_author else f'all:"{q}"'
    params = {
        "search_query": term,
        "start": 0,
        "max_results": limit,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = "http://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)
    try:
        text = _get(url, timeout=25).text
        items = parse_rss(text, limit=limit)
    except (requests.RequestException, ValueError):
        return []
    # Atom 里 link 是自闭合标签，简单解析器抓不到，从 <id> 里补
    ids = re.findall(r"<id>\s*https?://arxiv\.org/abs/([^<\s]+)\s*</id>", text)
    entries = re.findall(r"<entry>(.*?)</entry>", text, re.S)
    out = []
    for i, it in enumerate(items):
        title = (it.get("title") or "").strip()
        if not title:
            continue
        # arXiv 的 au: 检索很松，同名的别人的文章也会塞进来，得自己核
        if is_author:
            names = re.findall(r"<name>([^<]+)</name>", entries[i] if i < len(entries) else "")
            if not _names_hit(q, names):
                continue
        link = it.get("link") or ""
        if not link and i < len(ids):
            link = "https://arxiv.org/abs/" + re.sub(r"v\d+$", "", ids[i])
        out.append(
            {
                "title": title,
                "venue": "arXiv",
                "link": link,
                "source": "arXiv",
                "published": it.get("published") or "",
            }
        )
        if len(out) >= limit:
            break
    return out


def _cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


STOP_WORDS = {
    "the", "and", "for", "with", "from", "of", "in", "on", "to", "using",
    "based", "via", "into", "by", "an", "at", "as", "is", "are",
}


def _name_of(item: dict) -> str:
    return " ".join(f"{a.get('given','')}{a.get('family','')}" for a in (item.get("author") or []))


def _author_hit(q: str, item: dict) -> bool:
    """q 可能是 "Nieng Yan"，也可能只有姓。姓氏对得上，名的首字母也对得上才算。"""
    words = [w for w in re.split(r"[\s,.]+", q.strip()) if w]
    if not words:
        return False
    family = words[-1].lower()
    initial = ""
    if len(words) > 1:
        initial = re.sub(r"[^a-z]", "", words[0].lower())[:1]
    for a in item.get("author") or []:
        fam = (a.get("family") or "").lower()
        if not fam or (fam != family and family not in fam):
            continue
        if not initial:
            return True
        giv = re.sub(r"[^a-z]", "", (a.get("given") or "").lower())
        if giv and giv[:1] == initial:
            return True
    return False


def _stem(word: str) -> str:
    w = word.lower()
    for suf in ("ies", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def _word_hit(word: str, title: str) -> bool:
    return re.search(r"\b" + re.escape(_stem(word)), title.lower()) is not None


def _title_hit(q: str, title: str) -> bool:
    """标题里得真出现关键词。取最长那个词来卡，不然 "cell" 这种泛词能骗过去。"""
    if _cjk(q):
        return q in title
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", q) if w.lower() not in STOP_WORDS]
    if not words:
        return True
    key = max(words, key=len)
    return _word_hit(key, title)


def _epmc_author(q: str) -> str:
    """'Nieng Yan' -> 'Yan N'；只有一个词就按姓处理。"""
    words = [w for w in re.split(r"[\s,]+", q.strip()) if w]
    if not words:
        return ""
    if len(words) >= 2:
        return f"{words[-1]} {words[0][:1].upper()}"
    return words[0]


def _europepmc(q: str, days: int, limit: int = 4, journal: str = "") -> list[dict]:
    """Europe PMC 收全了 Nature/Science/Cell 这一挂，查作者比 Crossref 靠谱。"""
    auth = _epmc_author(q)
    if not auth:
        return []
    since = (datetime.now() - timedelta(days=max(1, days))).strftime("%Y-%m-%d")
    today = datetime.now().strftime("%Y-%m-%d")
    query = f'AUTH:"{auth}" AND (FIRST_PDATE:[{since} TO {today}])'
    if journal:
        query += f' AND JOURNAL:"{journal}"'
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(
        {"query": query, "format": "json", "pageSize": max(limit * 3, 12), "sort": "P_PDATE_D desc"}
    )
    try:
        # 这台机器到 ebi.ac.uk 握手本来就慢，宁可放弃也别把整轮追踪拖死
        data = _get(url, timeout=14).json()
    except (requests.RequestException, ValueError):
        return []
    out = []
    pattern = re.compile(r"\b" + re.escape(auth) + r"\b", re.I)
    for it in (data.get("resultList", {}).get("result") or []):
        title = html.unescape(it.get("title") or "").strip()
        if not title:
            continue
        # 只认作者串里真有这个人的
        if not pattern.search(it.get("authorString") or ""):
            continue
        doi = it.get("doi") or ""
        if doi:
            link = f"https://doi.org/{doi}"
        else:
            link = f"https://europepmc.org/article/{it.get('source') or 'MED'}/{it.get('id') or ''}"
        out.append(
            {
                "title": title,
                "venue": it.get("journalTitle") or "期刊",
                "link": link,
                "source": it.get("journalTitle") or "Europe PMC",
                "published": it.get("firstPublicationDate") or "",
            }
        )
        if len(out) >= limit:
            break
    return out


def _crossref(
    q: str,
    is_author: bool,
    issns: list[str],
    days: int,
    limit: int = 4,
    orcid: str = "",
    affil: str = "",
) -> list[dict]:
    since = (datetime.now() - timedelta(days=max(1, days))).strftime("%Y-%m-%d")
    params = {
        "rows": max(limit * 3, 12),
        "sort": "created",
        "order": "desc",
        "mailto": MAILTO,
        "select": "title,container-title,DOI,created,author",
    }
    if is_author and q:
        params["query.author"] = q
    elif not is_author:
        params["query.bibliographic"] = q
    if affil:
        params["query.affiliation"] = affil
    filters = [f"from-created-date:{since}"]
    if issns:
        filters.append("issn:" + ",".join(issns))
    if orcid:
        filters.append(f"orcid:{orcid}")
    params["filter"] = ",".join(filters)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    data = None
    for attempt in range(2):
        try:
            data = _get(url, timeout=25).json()
            break
        except (requests.RequestException, ValueError):
            # Crossref 对连续请求会给 429，停一下再来一次
            if attempt == 0:
                time.sleep(2.0)
    if not data:
        return []
    out = []
    for it in (data.get("message", {}).get("items") or []):
        title = html.unescape((it.get("title") or [""])[0] or "").strip()
        if not title:
            continue
        # Crossref 的检索很松，得自己再核一遍，别拿不相干的糊弄人
        if is_author and not orcid:
            if _cjk(q):
                hit = q in _name_of(it) or q in title
            else:
                hit = _author_hit(q, it)
        elif is_author and orcid:
            hit = True
        else:
            hit = _title_hit(q, title)
        if not hit:
            continue
        doi = it.get("DOI") or ""
        venue = html.unescape((it.get("container-title") or [""])[0] or "").strip()
        out.append(
            {
                "title": title,
                "venue": venue or "期刊",
                "link": f"https://doi.org/{doi}" if doi else "",
                "source": venue or "Crossref",
                "published": (it.get("created", {}) or {}).get("date-time", ""),
            }
        )
        if len(out) >= limit:
            break
    return out


# 没指定期刊时，默认去这几家转一圈
DEFAULT_SCAN = ["Nature", "Science", "Cell"]


def _scan_one(issn: str, days: int, pages: int = 2, rows: int = 50) -> list[dict]:
    """把一本刊最近几天的目录翻下来。一次要 50 条最稳，要更多就翻页。"""
    since = (datetime.now() - timedelta(days=max(1, days))).strftime("%Y-%m-%d")
    out: list[dict] = []
    cursor = "*"
    for _ in range(max(1, pages)):
        params = {
            "rows": rows,
            "cursor": cursor,
            "mailto": MAILTO,
            "select": "title,container-title,DOI,created,author",
            "filter": f"issn:{issn},from-created-date:{since}",
        }
        url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
        data = None
        for attempt in range(2):
            try:
                data = _get(url, timeout=20).json()
                break
            except (requests.RequestException, ValueError):
                if attempt == 0:
                    time.sleep(1.5)
        if not data:
            break
        msg = data.get("message", {})
        items = msg.get("items") or []
        for it in items:
            title = html.unescape((it.get("title") or [""])[0] or "").strip()
            if title:
                out.append(it)
        cursor = msg.get("next-cursor") or ""
        if not items or not cursor:
            break
    return out


def _scan_many(issns: list[str], days: int) -> dict[str, list[dict]]:
    """几本刊一起拉，别一本一本排队。"""
    from concurrent.futures import ThreadPoolExecutor

    pages: dict[str, list[dict]] = {}
    if not issns:
        return pages
    with ThreadPoolExecutor(max_workers=min(3, len(issns))) as pool:
        jobs = {pool.submit(_scan_one, issn, days): issn for issn in issns}
        for job, issn in jobs.items():
            try:
                pages[issn] = job.result()
            except Exception:
                pages[issn] = []
    return pages


def journal_scan(
    journals: list[str],
    days: int,
    keyword: str = "",
    author: str = "",
    affil: str = "",
    orcid: str = "",
    limit: int = 6,
) -> list[dict]:
    """按刊扫目录，再在本地拿关键词/作者去筛。"""
    names = list(journals or DEFAULT_SCAN)
    if orcid:
        return _crossref("", True, [], days, orcid=orcid, limit=limit)
    issns = [JOURNALS[n] for n in names if n in JOURNALS]
    issns += [n for n in names if ISSN_RE.match(n)]
    order = list(dict.fromkeys(issns))
    pages = _scan_many(order, days)
    out: list[dict] = []
    seen: set[str] = set()
    for issn in order:
        for it in pages.get(issn, []):
            title = html.unescape((it.get("title") or [""])[0] or "").strip()
            doi = it.get("DOI") or ""
            key = (doi or title).lower()
            if key in seen:
                continue
            # 该筛就得筛，Crossref 一页里什么都有
            if keyword and not _title_hit(keyword, title):
                continue
            if author and not _author_hit(author, it):
                continue
            seen.add(key)
            venue = html.unescape((it.get("container-title") or [""])[0] or "").strip()
            out.append(
                {
                    "title": title,
                    "venue": venue or "期刊",
                    "link": f"https://doi.org/{doi}" if doi else "",
                    "source": venue or "Crossref",
                    "published": (it.get("created", {}) or {}).get("date-time", ""),
                }
            )
            if len(out) >= limit:
                return out
    return out


def _journal_list(cfg: dict) -> list[str]:
    raw = list(cfg.get("journals") or [])
    if not raw:
        for it in cfg.get("papers") or []:
            if it.get("journals"):
                raw = list(it["journals"])
                break
    return [j for j in (resolve_journal(x) for x in raw) if j]


def _keyword_list(cfg: dict) -> list[str]:
    out = [str(x).strip() for x in (cfg.get("keywords") or []) if str(x).strip()]
    if out:
        return out
    # 兼容旧配置：papers 里 type=keyword 的那些
    return [
        str(x.get("q") or "").strip()
        for x in (cfg.get("papers") or [])
        if str(x.get("type") or "keyword") == "keyword" and str(x.get("q") or "").strip()
    ]


def papers(cfg: dict) -> list[dict]:
    """关键词 × 期刊：在你选的期刊里找这些词。"""
    journals = _journal_list(cfg)
    # 只选了 arXiv 就别去 Crossref 白跑
    only_arxiv = journals and all(j in ("arXiv",) for j in journals)
    out: list[dict] = []
    seen: set[str] = set()
    for q in _keyword_list(cfg):
        found = []
        if "arXiv" in journals or not journals:
            found += _arxiv(q, False)
        if not only_arxiv:
            found += journal_scan(journals, 7, keyword=q)
        for f in found:
            key = (f.get("link") or f["title"]).lower()
            if key in seen:
                continue
            seen.add(key)
            f["query"] = q
            f["kind"] = "keyword"
            out.append(f)
    return out


def _pinyin_names(raw: str) -> list[str]:
    """中文名换成英文候选：颜宁 -> ["Ning Yan"(名+姓), "Yan N"(姓+缩写), "Yan Ning"]"""
    if not _cjk(raw):
        return []
    try:
        from pypinyin import lazy_pinyin
    except ImportError:
        return []
    parts = [p.capitalize() for p in lazy_pinyin(raw) if p.strip()]
    parts = [p for p in parts if p and not _cjk(p)]
    if len(parts) < 2:
        return []
    family, given = parts[0], parts[1:]
    return [
        " ".join(given + [family]),
        family + " " + " ".join(g[:1] for g in given),
        " ".join([family] + given),
    ]


def _author_list(cfg: dict) -> list[dict]:
    items = []
    for x in cfg.get("authors") or []:
        if isinstance(x, str) and x.strip():
            items.append({"q": x.strip()})
        elif isinstance(x, dict) and str(x.get("q") or "").strip():
            items.append(dict(x))
    if items:
        return items
    # 兼容旧配置：papers 里 type=author 的那些
    return [
        {"q": x.get("q"), "journals": x.get("journals"), "days": x.get("days")}
        for x in (cfg.get("papers") or [])
        if str(x.get("type")) == "author" and str(x.get("q") or "").strip()
    ]


def authors(cfg: dict) -> list[dict]:
    """盯一个人。ORCID 一个号对一个人，最准；没号就名字（可带单位）三路交叉认。"""
    journals = _journal_list(cfg)
    issns = [JOURNALS[j] for j in journals if j in JOURNALS]
    issns += [j for j in journals if ISSN_RE.match(j)]
    out: list[dict] = []
    seen: set[str] = set()
    for item in _author_list(cfg):
        raw = str(item.get("q") or "").strip()
        orcid = str(item.get("orcid") or "").strip()
        affil = str(item.get("affil") or "").strip()
        name = raw
        if not orcid:
            name, extra, kind = _split_author(raw)
            if kind == "orcid":
                orcid = name
                name = ""
            elif extra:
                affil = affil or extra
        days = int(item.get("days") or 30)
        only = journals[0] if journals and journals[0] != "arXiv" else ""
        found = []
        if name and _cjk(name):
            # 中文名转拼音后同名的太多了（颜宁 / 宁燕 都是 "Ning Yan"），
            # 直接按刊翻目录、再用姓氏核，比拿名字去全库撞靠谱
            cand = _pinyin_names(name)
            latin = cand[0] if cand else ""
            if latin:
                found += journal_scan(journals, days, author=latin, affil=affil, limit=3)
            if not found:
                found += journal_scan(journals, days, author=name, affil=affil, limit=3)
        elif name:
            found += _arxiv(name, True)
            found += journal_scan(journals, days, author=name, affil=affil, limit=3)
        else:
            found += journal_scan(journals, days, orcid=orcid, limit=3)
        for f in found[:2]:
            key = (f.get("link") or f["title"]).lower()
            if key in seen:
                continue
            seen.add(key)
            f["query"] = raw
            f["affil"] = affil
            f["kind"] = "author"
            f["rough"] = bool(_cjk(raw))
            out.append(f)
    return out


# ---------------- 主页 / 博客 ----------------

HREF_RE = re.compile(r"""href=["']([^"']+)["']""", re.I)


def _feed_from_page(page_url: str) -> str:
    """在主页 HTML 里找它自己声明的 RSS/Atom，找不到再试几个常见路径。"""
    try:
        text = _get(page_url, timeout=20).text
    except requests.RequestException:
        return ""
    for tag in re.findall(r"<link\b[^>]*>", text, re.I):
        low = tag.lower()
        if "rss" in low or "atom" in low:
            m = HREF_RE.search(tag)
            if m:
                return urllib.parse.urljoin(page_url, m.group(1))
    for cand in ("/feed", "/feed.xml", "/rss", "/rss.xml", "/atom.xml", "/index.xml"):
        try:
            r = _get(urllib.parse.urljoin(page_url, cand), timeout=10)
            body = r.text.lstrip()
            if "xml" in (r.headers.get("content-type") or "") or body.startswith("<?xml"):
                return urllib.parse.urljoin(page_url, cand)
        except requests.RequestException:
            continue
    return ""


def _zhihu_posts(page_url: str, limit: int) -> list[dict]:
    """知乎主页的公开动态接口。被反爬挡了就返回空，不硬试。"""
    m = re.search(r"zhihu\.com/people/([^/?#]+)", page_url or "")
    if not m:
        return []
    token = m.group(1)
    api = (
        "https://www.zhihu.com/api/v4/members/"
        + urllib.parse.quote(token)
        + "/activities?limit="
        + str(max(limit * 2, 6))
        + "&desktop=true"
    )
    try:
        data = _get(api, timeout=15, headers={"Referer": "https://www.zhihu.com/"}).json()
    except (requests.RequestException, ValueError):
        return []
    out = []
    for it in data.get("data") or []:
        target = it.get("target") or {}
        title = (target.get("title") or "").strip()
        if not title:
            excerpt = re.sub(r"<[^>]+>", "", target.get("excerpt") or target.get("content") or "").strip()
            title = excerpt[:60]
        if not title:
            continue
        qid = target.get("id")
        if it.get("verb") == "MEMBER_ANSWER_QUESTION":
            q = (target.get("question") or {}).get("id")
            url = f"https://www.zhihu.com/question/{q}/answer/{qid}" if (q and qid) else page_url
        elif qid:
            url = f"https://zhuanlan.zhihu.com/p/{qid}"
        else:
            url = page_url
        out.append({"title": title, "link": url, "venue": "知乎", "source": "知乎", "published": ""})
        if len(out) >= limit:
            break
    return out


def homepage(url: str, limit: int = 2) -> list[dict]:
    """贴一个主页，能顺着摸到什么算什么。"""
    url = str(url or "").strip()
    if not url.startswith("http"):
        return []
    if "zhihu.com/people/" in url:
        got = _zhihu_posts(url, limit)
        if got:
            return got
    feed = _feed_from_page(url)
    if not feed:
        return []
    try:
        items = parse_rss(_get(feed, timeout=20).text, limit=limit)
    except (requests.RequestException, ValueError):
        return []
    out = []
    for it in items:
        title = (it.get("title") or "").strip()
        if not title:
            continue
        out.append(
            {
                "title": title,
                "link": it.get("link") or feed,
                "venue": "主页",
                "source": url,
                "published": it.get("published") or "",
            }
        )
    return out


def links(cfg: dict) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for url in cfg.get("links") or []:
        for it in homepage(str(url), limit=2):
            key = (it.get("link") or it["title"]).lower()
            if key in seen:
                continue
            seen.add(key)
            it["query"] = str(url)
            it["kind"] = "link"
            out.append(it)
    return out


# ---------------- 股票 ----------------

def _resolve_one(token: str) -> str:
    s = str(token or "").strip()
    if re.fullmatch(r"(sh|sz|bj)\d{6}", s, re.I):
        return s.lower()
    if re.fullmatch(r"\d{6}", s):
        if s[0] == "6":
            return "sh" + s
        if s[0] in "03":
            return "sz" + s
        if s[0] in "48":
            return "bj" + s
        return "sh" + s
    try:
        r = _get("https://smartbox.gtimg.cn/s3/?q=" + urllib.parse.quote(s) + "&t=all", timeout=10)
        m = re.search(r'"(.*?)"', r.text)
        if m:
            first = m.group(1).split("^")[0]
            parts = first.split("~")
            if len(parts) >= 3 and parts[1]:
                return f"{parts[0]}{parts[1]}".lower()
    except requests.RequestException:
        pass
    return ""


def resolve_stock(text: str) -> str:
    """'600519'、'sh600519'、'贵州茅台'、'600519 贵州茅台' 都变成腾讯认识的代码。"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    whole = _resolve_one(raw)
    if whole:
        return whole
    # "600519 贵州茅台"：逐个 token 试，代码优先
    for token in re.split(r"[\s,，、/|]+", raw):
        if not token:
            continue
        code = _resolve_one(token)
        if code:
            return code
    return ""


def quote(text: str) -> dict | None:
    code = resolve_stock(text)
    if not code:
        return None
    try:
        r = _get(f"https://qt.gtimg.cn/q={code}", timeout=10, headers={"Referer": "https://finance.sina.com.cn"})
        r.encoding = "gbk"
        body = r.text.split('"')
        if len(body) < 2:
            return None
        f = body[1].split("~")
        if len(f) < 5 or not f[3]:
            return None
        price = float(f[3])
        prev = float(f[4]) or price
        change = price - prev
        pct = (change / prev * 100) if prev else 0.0
        return {
            "code": code,
            "name": f[1],
            "price": price,
            "change": change,
            "pct": pct,
            "high": float(f[33]) if len(f) > 33 and f[33] else 0.0,
            "low": float(f[34]) if len(f) > 34 and f[34] else 0.0,
            "link": f"https://gu.qq.com/{code}",
        }
    except (requests.RequestException, ValueError, IndexError):
        return None


# ---------------- 资讯（必应，近 24 小时） ----------------

def bing_news(query: str, limit: int = 3, days: int = 1) -> list[dict]:
    age = {1: "age-lt1440", 3: "age-lt4320", 7: "age-lt10080"}.get(days, "age-lt1440")
    url = (
        "https://cn.bing.com/search?q="
        + urllib.parse.quote(query)
        + f"&qft=+filterui:{age}&setlang=zh-CN"
    )
    try:
        text = _get(url, timeout=20).text
    except requests.RequestException:
        return []
    hits = re.findall(r"<h2[^>]*><a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", text, re.S)
    bad = ("百度百科", "百度知道", "人民政府", "门户网站", "维基百科", "_知乎")
    out = []
    for link, raw in hits:
        title = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()
        if not title or len(title) < 8 or any(b in title for b in bad):
            continue
        out.append({"title": title, "link": html.unescape(link), "source": "必应"})
        if len(out) >= limit:
            break
    return out


def eastmoney_news(query: str, limit: int = 3, days: int = 1) -> list[dict]:
    """东方财富站内搜索：中文财经/科技词最准，还能拿到当天的时间。"""
    param = {
        "uid": "",
        "keyword": query,
        "type": ["cmsArticleWebOld"],
        "client": "web",
        "clientType": "web",
        "clientVersion": "curr",
        "param": {
            "cmsArticleWebOld": {
                "searchScope": "default",
                "sort": "default",
                "pageIndex": 1,
                "pageSize": max(limit * 3, 10),
                "preTag": "",
                "postTag": "",
            }
        },
    }
    url = (
        "https://search-api-web.eastmoney.com/search/jsonp?cb=cb&param="
        + urllib.parse.quote(json.dumps(param, ensure_ascii=False))
    )
    try:
        raw = _get(url, timeout=15, headers={"Referer": "https://so.eastmoney.com/"}).text
        data = json.loads(raw[raw.find("(") + 1 : raw.rfind(")")])
    except (requests.RequestException, ValueError):
        return []
    since = (datetime.now() - timedelta(days=max(1, days))).strftime("%Y-%m-%d")
    out = []
    for it in (data.get("result") or {}).get("cmsArticleWebOld") or []:
        title = html.unescape(re.sub(r"<[^>]+>", "", it.get("title") or "")).strip()
        when = str(it.get("date") or "")
        if not title or len(title) < 6:
            continue
        if when[:10] and when[:10] < since:
            continue
        out.append(
            {
                "title": title,
                "link": it.get("url") or "",
                "source": "东财",
                "published": when,
            }
        )
        if len(out) >= limit:
            break
    return out


def stock_news(quote_item: dict, limit: int = 2) -> list[dict]:
    if not quote_item:
        return []
    name = quote_item.get("name") or ""
    hits = eastmoney_news(name, limit=limit, days=1)
    if hits:
        return hits
    return bing_news(f'"{name}" 股票', limit=limit, days=1)


def news(keyword: str, limit: int = 3) -> list[dict]:
    hits = eastmoney_news(keyword, limit=limit, days=1)
    return hits or bing_news(keyword, limit=limit, days=1)