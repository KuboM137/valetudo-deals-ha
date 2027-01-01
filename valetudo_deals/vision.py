"""Optional local CLIP image retrieval and OCR; no listing images sent to an AI API."""
import hashlib
import io
import json
import logging
import re
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

import watcher

LOG = logging.getLogger(__name__)
HERE = Path(__file__).parent
MODEL_URL = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6ef1ebc8b0766a7a8d11b146462c99cdf74dd22d/onnx/vision_model_quantized.onnx"
MODEL_SHA = "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"
REFERENCE_HOSTS = {"valetudo.cloud", "robotinfo.dev", "dontvacuum.me", "www.dontvacuum.me"}
BAZOS_HOSTS = {"elektro.bazos.sk", "www.bazos.sk", "bazos.sk"}
MODEL_HOSTS = {"huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs.hf.co", "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co", "cdn-lfs-us-1.hf.co", "cas-bridge.xethub-eu.hf.co", "cas-server.xethub.hf.co", "cas-server.xethub-eu.hf.co", "transfer.xethub.hf.co", "transfer.xethub-eu.hf.co", "us.aws.cdn.hf.co", "us.gcp.cdn.hf.co"}
UA = "ValetudoDealWatcher/0.2.1 (personal listing monitor)"

class DownloadError(ValueError):
    """Safe diagnostic text; never contains a signed URL."""

def error_detail(exc):
    if isinstance(exc, DownloadError):
        return str(exc)
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, URLError):
        return f"Network error ({type(exc.reason).__name__})"
    return type(exc).__name__

def allowed(url, hosts):
    try:
        p = urlsplit(url)
        return p.scheme == "https" and p.hostname in hosts and p.port in (None, 443) and not p.username and not p.password
    except ValueError:
        return False

class RestrictedRedirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl, self.hosts):
            raise DownloadError(f"Unexpected redirect host blocked: {urlsplit(newurl).hostname!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def download(url, hosts, limit, timeout=12):
    if not allowed(url, hosts):
        raise DownloadError(f"Unexpected URL host blocked: {urlsplit(url).hostname!r}")
    req = Request(url, headers={"User-Agent": UA})
    opener = build_opener(RestrictedRedirect(hosts))
    with opener.open(req, timeout=timeout) as response:
        data = response.read(limit+1)
    if len(data) > limit:
        raise DownloadError(f"Download exceeded {limit} bytes")
    return data

class ImageLinks(HTMLParser):
    def __init__(self, url, hosts):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.hosts = hosts
        self.links = []
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        keys = {"a":("href",), "img":("src","data-src"), "meta":("content",) if d.get("property") == "og:image" else ()}
        for key in keys.get(tag, ()):
            if not d.get(key):
                continue
            url = urljoin(self.url, d[key])
            if allowed(url, self.hosts) and re.search(r"\.(?:jpg|jpeg|png|webp)$", urlsplit(url).path, re.I) and url not in self.links:
                self.links.append(url)

def listing_images(html, url, listing_id):
    p = ImageLinks(url, BAZOS_HOSTS)
    p.feed(html)
    # Only photos of this listing; exclude suggestions, logos, ads, related listings.
    pattern = re.compile(r"/img/\d+t?/\d+/"+re.escape(str(listing_id))+r"\.(?:jpg|jpeg|png|webp)$", re.I)
    links = [u for u in p.links if pattern.search(urlsplit(u).path)]
    full = [u for u in links if not re.search(r"/img/\d+t/",urlsplit(u).path)]
    return full or links

def rank_vectors(queries, rows):
    """Cosine similarity over normalized embeddings, best per distinct model."""
    scores = {}
    for row in rows:
        score = max(sum(a*b for a,b in zip(q,ref)) for q in queries for ref in row["vectors"])
        name = row["model"]
        if name not in scores or score > scores[name]:
            scores[name] = score
    return sorted(scores.items(), key=lambda p:p[1], reverse=True)

def choose(ranked, threshold, margin):
    if not ranked or ranked[0][1] < threshold:
        return None
    if len(ranked) < 2 or ranked[0][1] - ranked[1][1] < margin:
        return None
    return ranked[0][0]

def photo_deal(item, cfg, result, base):
    """A visual candidate never overrides the advertised model or proves rootability."""
    if not watcher.eligible(item, cfg):
        return None
    if not result:
        return base
    if result.get("rejected"):
        return None
    by_name = {m["name"]:m for m in cfg["models"]}
    photo = result.get("model")
    method = result.get("method")
    candidates = result.get("candidates", [])
    summary = ", ".join(f"{n} ({s:.2f})" for n,s in candidates[:3])
    hint = f"Photo check: {method}: {photo}." if photo else "Photo check: inconclusive."
    if summary:
        hint += " Similarity: "+summary+". Scores are not probabilities."
    hint += " Check label and hardware revision before buying."
    if base and not base["model"].startswith("Unidentified"):
        return dict(base, note=(base["note"]+" "+hint).strip())
    # A vague Roborock listing must not be relabelled Dreame by resemblance.
    brands = watcher.brand_names(item.get("title","")) or watcher.brand_names(item.get("description",""))
    if photo in by_name and brands and photo.split()[0] not in brands:
        return None
    if photo not in by_name:
        return dict(base,note=(base["note"]+" "+hint).strip()) if base else None
    m = by_name[photo]
    if not m.get("enabled", True):
        return None
    price = watcher.price_value(item["price"])
    if price is None and (m["exceptional_only"] or not cfg["include_negotiable_known"]):
        return None
    if price is not None and price > m["max_price"]:
        return None
    label = ("Exceptional repeat candidate: " if m["exceptional_only"] else "Possible match: ")+photo
    return dict(item, model=label, limit=m["max_price"], numeric_price=price, note=(hint+" "+m["note"]).strip())

class Vision:
    def __init__(self, directory, cfg):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True,exist_ok=True)
        self.cfg = cfg
        self.cache_file = self.dir/"listing_results_v2.json"
        self.ref_file = self.dir/"reference_vectors.json"
        self.cache = self._read(self.cache_file,{})
        if not isinstance(self.cache,dict):
            self.cache = {}
        self.refs = self._read(self.ref_file,{})
        self.session = None
        self.budget = 0
        self.retry_after = 0
        self.model_retry_after = 0
        self.index_checked = False
        self.active_refs = []
        self.failed_refs = {}
        self.sources = json.loads((HERE/"references.json").read_text()) + cfg["extra_references"]

    @staticmethod
    def _read(path, default):
        try:
            return json.loads(path.read_text())
        except (OSError,ValueError):
            return default

    @staticmethod
    def _write(path,value):
        t = path.with_suffix(".tmp")
        t.write_text(json.dumps(value,ensure_ascii=False))
        t.replace(path)

    def prune_cache(self):
        now = time.time()
        retained = {k:v for k,v in self.cache.items()
                    if isinstance(v,dict) and isinstance(v.get("at"),(int,float))
                    and now-v["at"] < 86400*(7 if v.get("result") else 1)}
        retained = dict(sorted(retained.items(),key=lambda kv:kv[1]["at"],reverse=True)[:2000])
        if retained != self.cache:
            self.cache = retained
            self._write(self.cache_file,self.cache)

    def start_scan(self):
        self.prune_cache()
        self.budget = self.cfg["vision_listings_per_scan"]
        self.index_checked = False

    def load_model(self):
        if self.session is not None:
            return
        import onnxruntime as ort
        model = self.dir/"clip_vision.onnx"
        if not model.exists() or hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA:
            LOG.info("Downloading pinned quantized CLIP image encoder (~89 MB).")
            b = download(MODEL_URL, MODEL_HOSTS, 100_000_000, 120)
            if hashlib.sha256(b).hexdigest() != MODEL_SHA:
                raise DownloadError("CLIP model checksum mismatch")
            tmp = model.with_suffix(".tmp")
            tmp.write_bytes(b)
            tmp.replace(model)
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.cfg["vision_cpu_threads"]
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])

    def prepare_index(self):
        """Progress model references even if listings have readable OCR labels."""
        if time.time() < self.model_retry_after or time.time() < self.retry_after:
            return []
        try:
            self.load_model()
            return self.index()
        except Exception as exc:
            self.model_retry_after = time.time() + 1800
            LOG.warning("CLIP encoder unavailable (%s); OCR and text scans remain active.", error_detail(exc))
            return []

    @staticmethod
    def image(data):
        from PIL import Image,ImageOps
        Image.MAX_IMAGE_PIXELS = 20_000_000
        with Image.open(io.BytesIO(data)) as im:
            if im.width*im.height > 20_000_000:
                raise ValueError("Too many pixels")
            return ImageOps.exif_transpose(im).convert("RGB")

    def embed(self,image):
        import numpy as np
        from PIL import Image,ImageOps
        self.load_model()
        im = ImageOps.fit(image,(224,224),method=Image.Resampling.BICUBIC)
        x = np.asarray(im,dtype=np.float32)/255
        x = (x-np.array([.48145466,.4578275,.40821073],dtype=np.float32))/np.array([.26862954,.26130258,.27577711],dtype=np.float32)
        x = np.ascontiguousarray(x.transpose(2,0,1)[None])
        v = self.session.run(["image_embeds"],{"pixel_values":x})[0][0]
        if not np.all(np.isfinite(v)) or np.linalg.norm(v) == 0:
            raise ValueError("Invalid embedding")
        return (v/np.linalg.norm(v)).tolist()

    def crops(self, im, strip):
        if strip and im.width > 2*im.height:
            # Official reference images are horizontal strips of different views.
            n = max(2, round(im.width/im.height))
            return [im.crop((round(i*im.width/n),0,round((i+1)*im.width/n),im.height)) for i in range(n)]
        return [im]

    def index(self):
        # Build incrementally, avoiding repeated downloads; reference vectors only.
        if self.index_checked:
            return self.active_refs
        self.index_checked = True
        active = []
        downloads = 0
        for src in self.sources:
            key = hashlib.sha256(json.dumps(src,sort_keys=True).encode()).hexdigest()
            if key in self.refs:
                active.append(self.refs[key])
                continue
            if downloads >= 8 or time.time() < self.failed_refs.get(key,0):
                continue
            downloads += 1
            try:
                blob = download(src["url"], REFERENCE_HOSTS, 8_000_000)
                if src.get("gallery"):
                    p=ImageLinks(src["url"],REFERENCE_HOSTS)
                    p.feed(blob.decode("utf-8",errors="replace"))
                    urls = [u for u in p.links if urlsplit(u).hostname == urlsplit(src["url"]).hostname][:8]
                    vectors = [self.embed(self.image(download(u,REFERENCE_HOSTS,8_000_000))) for u in urls]
                else:
                    im = self.image(blob)
                    vectors = [self.embed(c) for c in self.crops(im,src.get("strip",False))]
                if not vectors:
                    continue
                row = {"model":src["model"],"vectors":vectors}
                self.refs[key] = row
                active.append(row)
                self._write(self.ref_file,self.refs)
                time.sleep(.4)
            except Exception as exc:
                LOG.warning("Reference %s unavailable: %s",src["model"],error_detail(exc))
                # Cool down failed URLs and stop this scan's downloads.
                self.failed_refs[key] = time.time()+3600
                downloads = 8
        # A partial catalog can still give OCR; do not make visual guesses until coverage is broad.
        if len({r["model"] for r in active} & {m["name"] for m in self.cfg["models"]}) < 40:
            self.active_refs = []
            return []
        self.active_refs = active
        return active

    def ocr(self,im):
        from PIL import ImageOps
        img=ImageOps.grayscale(im)
        img.thumbnail((1800,1800))
        b=io.BytesIO()
        img.save(b,format="PNG")
        proc=subprocess.run(["tesseract","stdin","stdout","-l","eng","--psm","11"],input=b.getvalue(),capture_output=True,timeout=10,check=True)
        text = proc.stdout.decode(errors="replace")
        if watcher.UNSUPPORTED_BRAND.search(watcher.normalize(text)) or watcher.unknown_declared_brand(text):
            return "__unsupported_brand__"
        model=watcher.find_model(text,self.cfg)
        # Never retain raw OCR output; serial labels can contain private identifiers.
        return model["name"] if model else None

    def analyze(self,item):
        if time.time() < self.retry_after:
            return None
        key = item["id"]
        existing=self.cache.get(key)
        if existing and time.time()-existing["at"] < (86400*7 if existing["result"] else 86400):
            return existing["result"]
        if not self.budget:
            return None
        self.budget -= 1
        try:
            html=download(item["url"],BAZOS_HOSTS,3_000_000).decode("utf-8",errors="replace")
            urls=listing_images(html,item["url"],key)[:self.cfg["vision_photos_per_listing"]]
            if not urls:
                self.cache[key]={"at":time.time(),"result":None}
                self.prune_cache()
                self._write(self.cache_file,self.cache)
                return None
            photos=[self.image(download(u,BAZOS_HOSTS,8_000_000)) for u in urls]
            ocr_names=set()
            if self.cfg["ocr_model_labels"]:
                for im in photos:
                    try:
                        name=self.ocr(im)
                        if name: ocr_names.add(name)
                    except (OSError,subprocess.SubprocessError):
                        LOG.warning("OCR unavailable for one image.")
            if "__unsupported_brand__" in ocr_names:
                result={"model":None,"method":"Unsupported brand detected by OCR","candidates":[],"rejected":True}
            elif len(ocr_names)==1:
                result={"model":next(iter(ocr_names)),"method":"OCR model-name/code match","candidates":[]}
            elif len(ocr_names)>1:
                result={"model":None,"method":"Conflicting OCR labels","candidates":[]}
            else:
                rows=self.prepare_index()
                if not rows:
                    return None
                ranked=rank_vectors([self.embed(im) for im in photos], rows)
                result={"model":choose(ranked,self.cfg["vision_similarity_percent"]/100,self.cfg["vision_margin_percent"]/100),"method":"visual resemblance only","candidates":ranked[:3]}
            self.cache[key]={"at":time.time(),"result":result}
            # Never persist raw seller photos or OCR text.
            self.prune_cache()
            self._write(self.cache_file,self.cache)
            return result
        except Exception as exc:
            self.retry_after=time.time()+1800
            LOG.warning("Image analysis unavailable (%s); continuing text scans.",error_detail(exc))
            return None

    def review(self,item,base):
        title=watcher.normalize(item["title"])
        description=watcher.normalize(item["description"])
        if not watcher.eligible(item, self.cfg):
            return None
        name=watcher.find_model(title,self.cfg)
        if name is None and not watcher.explicit_model(title):
            name=watcher.find_model(description,self.cfg)
        if name:
            if not base or not self.cfg["verify_named_models"]:
                return base
        else:
            if not self.cfg["recognize_unknown_models"]:
                return base
            price=watcher.price_value(item["price"])
            if price is not None and price>self.cfg["vision_price_limit"]:
                return base
            if price is None and not self.cfg["include_negotiable_known"]:
                return base
            # Explicit unsupported product names are not automatically relabelled.
            if watcher.explicit_model(title):
                return base
            if not self.cfg["vision_scan_generic"] and not watcher.brand_names(title+" "+description):
                return base
        return photo_deal(item,self.cfg,self.analyze(item),base)
