"""Bound browser-origin policy and actual incoming request bytes at the ASGI edge.

Only browser-supplied Origin / Fetch Metadata are checked; native API clients
without these headers use bearer authentication. No CORS permissions are added.
"""
from starlette.datastructures import Headers,MutableHeaders
from starlette.responses import JSONResponse
from uuid import uuid4
import re

UNSAFE={"POST","PUT","PATCH","DELETE"}
MAX_JSON=64*1024
MAX_EVAL=256*1024
MAX_UPLOAD=6*1024*1024

def body_limit(path,method):
    if method=="POST" and (path=="/api/v1/knowledge/documents" or re.fullmatch(r"/api/v1/knowledge/documents/[^/]+/versions",path)):
        return MAX_UPLOAD
    if method=="POST" and path in {"/api/v1/imports","/api/v1/imports/preview"}:return MAX_UPLOAD
    if method=="POST" and path.rstrip("/")=="/api/v1/evaluations":return MAX_EVAL
    return MAX_JSON

class HTTPSecurity:
    def __init__(self,app,origins):
        self.app=app;self.origins=frozenset(origins)
    async def __call__(self,scope,receive,send):
        if scope["type"]!="http":return await self.app(scope,receive,send)
        headers=Headers(scope=scope)
        path=scope.get("path","");method=scope.get("method","")
        async def secure_send(message):
            if message["type"]=="http.response.start":
                h=MutableHeaders(scope=message)
                h.setdefault("Cache-Control","no-store")
                h.setdefault("X-Content-Type-Options","nosniff")
                h.setdefault("X-Frame-Options","DENY")
                h.setdefault("Referrer-Policy","no-referrer")
                h.setdefault("Permissions-Policy","camera=(), microphone=(), geolocation=()")
                h.setdefault("Content-Security-Policy","frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            await send(message)
        async def reject(code,msg):
            correlation_id=uuid4().hex
            response=JSONResponse({"detail":msg,"request_id":correlation_id},status_code=code,headers={"X-Request-ID":correlation_id})
            await response(scope,receive,secure_send)
        if method in UNSAFE:
            origin=headers.getlist("origin")
            fetch=headers.get("sec-fetch-site","")
            if len(origin)>1 or (origin and origin[0] not in self.origins) or fetch=="cross-site":
                return await reject(403,"Browser request origin not allowed")
            # Content-Length is an early optimization, not the security limit.
            limit=body_limit(path,method)
            declared=headers.getlist("content-length")
            if len(declared)>1 or (declared and (not declared[0].isascii() or not declared[0].isdecimal() or len(declared[0])>12)):
                return await reject(400,"Invalid Content-Length")
            if declared and int(declared[0])>limit:return await reject(413,"Request body exceeds allowed size")
            if headers.get("content-encoding","identity").lower()!="identity":
                return await reject(415,"Compressed request bodies are not supported")
            parts=[];size=0
            while True:
                message=await receive()
                if message["type"]=="http.disconnect":return
                if message["type"]!="http.request":return await reject(400,"Invalid request body")
                data=message.get("body",b"");size+=len(data)
                if size>limit:return await reject(413,"Request body exceeds allowed size")
                if data:parts.append(data)
                if not message.get("more_body",False):break
            if declared and int(declared[0])!=size:return await reject(400,"Content-Length does not match body")
            body=b"".join(parts);parts.clear()
            delivered=False
            original_receive=receive
            async def replay():
                nonlocal delivered
                if delivered:return await original_receive()
                delivered=True
                return {"type":"http.request","body":body,"more_body":False}
            receive=replay
        return await self.app(scope,receive,secure_send)
