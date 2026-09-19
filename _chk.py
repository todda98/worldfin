import urllib.request,re
h=urllib.request.urlopen("http://127.0.0.1:8003/t/AAPL",timeout=15).read().decode()
print("len:",len(h))
for t in re.findall(r"<script[^>]*src=\"([^"]+)\"",h): print("script:",t)
r=urllib.request.urlopen("http://127.0.0.1:8003/t/AAPL",timeout=15)
print("Cache-Control:",r.headers.get("Cache-Control"))
m=re.search(r"height[\s:=]+(\d{3,4})",h)
print("height-ish:",m.group(0)[:60] if m else None)
