"""Loopback-only FastAPI application. No repository content is stored in SQLite."""
from contextlib import closing
import sqlite3
import time
import secrets
from copy import deepcopy
import threading
from pathlib import Path
from typing import Literal
import socket
import webbrowser
import uvicorn
from fastapi import FastAPI, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from swagger_ui_bundle import swagger_ui_path
from repolens import (HERE, EXT, EXTRA, SKIP, IGNORE_NAME, SENSITIVE, FILE_LIMIT, BATCH_LIMIT,
                      COUNT_LIMIT, Index, describe)
from retrieval import retrieve, ready
from qa import PROVIDERS, Turn, Generate, generate, destination, snippets, local_ready

Mode = Literal["exact","glossary","vector","hybrid"]


class Session(BaseModel):
    key: str = Field(default="",max_length=100)


class Search(Session):
    q: str = Field(default="",max_length=500)
    mode: Mode = "glossary"
    paths: list[str] | None = None


class Prepare(Search):
    history: list[Turn] = Field(default_factory=list,max_length=2)


class Upload(Session):
    entries: list[dict[str,str]] = Field(min_length=1,max_length=COUNT_LIMIT)
    folder: str = ""


def create_app(idx, data_dir=None):
    app = FastAPI(title="RepoLens",version="0.5.0", docs_url=None, redoc_url=None)
    sessions, tickets = {}, {}
    lock = threading.RLock()
    data_dir = Path(data_dir or HERE/".state")
    data_dir.mkdir(exist_ok=True,parents=True)
    db = data_dir/"metrics.sqlite3"

    def record(action, files, blocks):
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS metrics (created_at INTEGER, action TEXT, files INTEGER, blocks INTEGER)")
            conn.execute("INSERT INTO metrics VALUES (?, ?, ?, ?)",(int(time.time()), action, files, blocks))
            conn.execute("DELETE FROM metrics WHERE rowid NOT IN (SELECT rowid FROM metrics ORDER BY rowid DESC LIMIT 100)")
    record("start",len(idx.files),len(idx.blocks))

    def purge(key):
        sessions.pop(key,None)
        for ticket in [t for t,v in tickets.items() if v["key"]==key]:
            del tickets[ticket]

    def clean():
        now = time.monotonic()
        for key in [k for k,v in sessions.items() if now-v[0]>3600]:
            purge(key)
        for key in [k for k,v in tickets.items() if now-v["at"]>600]:
            del tickets[key]

    def active(key):
        with lock:
            clean()
            if not key:
                return idx
            if key not in sessions:
                raise ValueError("临时索引已失效，请重新选择文件。")
            sessions[key] = (time.monotonic(),sessions[key][1])
            return sessions[key][1]

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"error":"输入无效，请核对问题长度、模型和所选片段。"},422)

    @app.exception_handler(ValueError)
    async def error(request, exc):
        return JSONResponse({"error":str(exc)},400)

    @app.middleware("http")
    async def guard(request:Request, call_next):
        host = request.headers.get("host","")
        if (request.url.hostname!="127.0.0.1" or "@" in host
                or request.headers.get("sec-fetch-site")=="cross-site"):
            return JSONResponse({"error":"仅限本机访问。"},403)
        if request.method=="POST":
            if request.headers.get("origin")!="http://"+host or request.headers.get("content-type","").split(";")[0]!="application/json":
                return JSONResponse({"error":"请使用本机同源页面。"},403)
            size = request.headers.get("content-length","")
            if not size.isdigit() or len(size)>9 or int(size)>(13 if request.url.path=="/index" else 2)*1024*1024:
                return JSONResponse({"error":"请求过大或长度无效。"},413)
        resp = await call_next(request)
        resp.headers["Cache-Control"]="no-store"
        resp.headers["Referrer-Policy"]="no-referrer"
        resp.headers["Content-Security-Policy"]=("default-src 'none'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        return resp

    @app.get("/",include_in_schema=False)
    def home():
        return HTMLResponse((HERE/"index.html").read_text(encoding="utf8"))

    app.mount("/swagger",StaticFiles(directory=swagger_ui_path),name="swagger")

    @app.get("/swagger-spec.json",include_in_schema=False)
    def swagger_spec():
        # This offline Swagger UI supports OpenAPI 3.0. Keep the native schema intact.
        def compat(obj):
            if isinstance(obj,dict):
                if "const" in obj:
                    obj["enum"]=[obj.pop("const")]
                if "anyOf" in obj and {"type":"null"} in obj["anyOf"]:
                    variants=[v for v in obj.pop("anyOf") if v!={"type":"null"}]
                    obj.update(variants[0] if len(variants)==1 else {"anyOf":variants})
                    obj["nullable"]=True
                for child in obj.values():
                    compat(child)
            elif isinstance(obj,list):
                for child in obj:
                    compat(child)
        spec=deepcopy(app.openapi())
        spec["openapi"]="3.0.3"
        compat(spec)
        return spec

    @app.get("/docs",include_in_schema=False)
    def docs():
        return get_swagger_ui_html(openapi_url="/swagger-spec.json",title="RepoLens API",
              swagger_js_url="/swagger/swagger-ui-bundle.js",swagger_css_url="/swagger/swagger-ui.css",
              swagger_favicon_url="/swagger/favicon-32x32.png",swagger_ui_parameters={"validatorUrl":None})

    @app.get("/files",summary="启动仓库与可用模型")
    def files():
        return dict(**describe(idx),extensions=sorted(EXT|EXTRA),skip=sorted(SKIP),
                    ignore=IGNORE_NAME.pattern,sensitive=SENSITIVE.pattern,fileLimit=FILE_LIMIT,
                    batchLimit=BATCH_LIMIT,countLimit=COUNT_LIMIT,providers=PROVIDERS,
                    vectorReady=ready(),localReady=local_ready())

    @app.post("/index",summary="建立本机临时索引")
    def install(body:Upload):
        index = Index.from_selection(body.entries,body.folder)
        record("index",len(index.files),len(index.blocks))
        key = secrets.token_urlsafe(24)
        with lock:
            clean()
            if body.key:
                purge(body.key)
            if len(sessions)>=3:
                purge(min(sessions,key=lambda k:sessions[k][0]))
            sessions[key]=(time.monotonic(),index)
        return dict(**describe(index),key=key)

    @app.post("/release",summary="移除临时索引")
    def release(body:Session):
        if body.key:
            with lock:
                purge(body.key)
        return {}

    @app.get("/search",summary="检索启动仓库")
    def get_search(q:str=Query("",max_length=500),mode:Mode="glossary",file:list[str]|None=Query(None)):
        return retrieve(idx,q,mode,file)

    @app.post("/search",summary="检索已选择的文件")
    def search(body:Search):
        return retrieve(active(body.key),body.q,body.mode,body.paths)

    @app.post("/qa/prepare",summary="本地检索并生成待确认的源码片段")
    def prepare(body:Prepare):
        if not body.q.strip():
            raise ValueError("请先输入问题。")
        index = active(body.key)
        query = body.q.strip()
        if body.history:
            query = (query+" "+body.history[-1].question)[:500]
        result = retrieve(index,query,body.mode,body.paths)
        context = snippets(result["hits"])
        if not context:
            raise ValueError("当前范围没有可引用的代码，请换个问题或选择其他文件。")
        token = secrets.token_urlsafe(24)
        card = dict(key=body.key,q=body.q,history=[t.model_dump() for t in body.history],
                    context=context,at=time.monotonic())
        with lock:
            active(body.key)
            if len(tickets)>=32:
                del tickets[min(tickets,key=lambda k:tickets[k]["at"])]
            tickets[token]=card
        return dict(q=body.q,ticket=token,history=card["history"],context=context)

    @app.post("/qa/answer",summary="确认后生成回答，按行返回 JSON 流")
    def answer(body:Generate):
        if not body.confirmed:
            raise ValueError("需要确认所选源码和模型。")
        with lock:
            clean()
            card = tickets.get(body.ticket)
            if not card:
                raise ValueError("预览已失效，请重新检索并确认。")
            chosen = [s for s in card["context"] if s["id"] in body.selected]
            if not chosen or len(chosen)!=len(body.selected):
                raise ValueError("来源编号无效或重复。")
        endpoint = destination(body)
        with lock:
            if tickets.pop(body.ticket,None) is not card:
                raise ValueError("请重新确认所选片段。")
        return StreamingResponse(generate(body,endpoint,card,chosen),media_type="application/x-ndjson",
                                 headers={"X-Accel-Buffering":"no"})

    return app


def serve(index, port, launch):
    app = create_app(index)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",port))
        sock.listen(128)
        actual = sock.getsockname()[1]
        url = f"http://127.0.0.1:{actual}/"
        cfg = uvicorn.Config(app,host="127.0.0.1",port=actual,access_log=False,
                             proxy_headers=False,log_level="warning",ws="none")
        print(url,"  Ctrl+C 停止",flush=True)
        if launch:
            webbrowser.open(url)
        uvicorn.Server(cfg).run(sockets=[sock])
