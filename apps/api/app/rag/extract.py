"""Bounded, non-executable extraction. No remote resources, OCR, or macro execution."""
from dataclasses import dataclass
from io import BytesIO,StringIO
import csv,re,unicodedata,zipfile
from pathlib import PurePath
from pypdf import PdfReader
from docx import Document as DocxDocument
from app.rag.contracts import ChunkSettings,RAGFailure

MAX_BYTES=5*1024*1024
MAX_TEXT=600_000
MAX_CHUNKS=1600
EXTENSIONS={".pdf",".txt",".md",".markdown",".docx",".csv"}
@dataclass(frozen=True)
class Part:
    text:str
    page:int|None=None
    section:str|None=None

def normalize(text:str):
    t=unicodedata.normalize("NFKC",text).replace("\r\n","\n").replace("\r","\n")
    t="".join(c for c in t if c in "\n\t" or (ord(c)>=32 and ord(c)!=127 and unicodedata.category(c)!="Cf"))
    t=re.sub(r"[ \t]+"," ",t)
    return re.sub(r"\n{3,}","\n\n",t).strip()

def validate_file(name:str,raw:bytes):
    filename=PurePath(name.replace("\\","/")).name
    if not filename or len(filename)>200 or any(ord(c)<32 for c in filename):
        raise RAGFailure("invalid_filename","Invalid or excessively long filename.")
    ext=PurePath(filename).suffix.lower()
    if ext not in EXTENSIONS:raise RAGFailure("unsupported_file","Supported files: PDF, TXT, Markdown, DOCX, CSV.")
    if not raw or len(raw)>MAX_BYTES:raise RAGFailure("file_size","File must contain data and be no larger than 5 MiB.")
    if ext==".pdf" and not raw.startswith(b"%PDF-"):raise RAGFailure("invalid_pdf","File does not have a PDF header.")
    if ext==".docx":
        try:
            with zipfile.ZipFile(BytesIO(raw)) as z:
                infos=z.infolist()
                if len(infos)>1500 or sum(i.file_size for i in infos)>25*1024*1024:raise RAGFailure("archive_limit","DOCX archive is too large to extract.")
                names={i.filename for i in infos}
                if len(names)!=len(infos) or any(i.flag_bits&1 or i.file_size>12*1024*1024 or i.filename.startswith(("/", "\\")) or ".." in i.filename.replace("\\","/").split("/") for i in infos):
                    raise RAGFailure("archive_limit","DOCX contains duplicate, encrypted, unsafe or oversized archive entries.")
                if "word/document.xml" not in names or "[Content_Types].xml" not in names or any("vbaproject" in n.lower() for n in names):
                    raise RAGFailure("invalid_docx","File must be a non-macro DOCX document.")
        except (zipfile.BadZipFile,ValueError):raise RAGFailure("invalid_docx","Invalid DOCX archive.") from None
    if ext not in {".pdf",".docx"}:
        try:
            text=raw.decode("utf-8-sig")
            if "\x00" in text:raise UnicodeError()
        except UnicodeError:raise RAGFailure("invalid_text","Text and CSV files must use UTF-8 encoding.") from None
    return filename,ext

def extract(filename,raw):
    _,ext=validate_file(filename,raw)
    parts=[]
    try:
        if ext==".pdf":
            reader=PdfReader(BytesIO(raw))
            if reader.is_encrypted:raise RAGFailure("encrypted_pdf","Encrypted PDFs are not supported.")
            if len(reader.pages)>150:raise RAGFailure("page_limit","PDF exceeds 150 pages.")
            for i,page in enumerate(reader.pages,1):
                # Limit compressed PDF page streams before text extraction.
                content=page.get_contents()
                if content is not None and len(content.get_data())>8*1024*1024:
                    raise RAGFailure("page_limit","A PDF page exceeds the extraction budget.")
                parts.append(Part(page.extract_text() or "",i,None))
        elif ext==".docx":
            doc=DocxDocument(BytesIO(raw));heading=None;group=[]
            def save():
                if group:parts.append(Part("\n".join(group),None,heading))
            for item in doc.paragraphs:
                if item.style and item.style.name.startswith("Heading"):
                    save();group=[];heading=item.text.strip()[:200]
                group.append(item.text)
            save()
            for index,table in enumerate(doc.tables,1):
                parts.append(Part("\n".join(" | ".join(cell.text for cell in row.cells) for row in table.rows),None,f"Table {index}"))
        elif ext==".csv":
            reader=csv.reader(StringIO(raw.decode("utf-8-sig")),strict=True)
            headers=next(reader,[])
            if not headers or len(headers)>100:raise RAGFailure("invalid_csv","CSV must have a header and at most 100 columns.")
            for i,row in enumerate(reader,2):
                if i>3000:raise RAGFailure("row_limit","CSV exceeds 3,000 rows.")
                if len(row)!=len(headers):raise RAGFailure("invalid_csv","CSV rows must match the header.")
                line=" | ".join(f"{k}: {v}" for k,v in zip(headers,row))
                parts.append(Part(line,None,f"CSV row {i}"))
        elif ext in {".md",".markdown"}:
            heading=None;group=[]
            for line in raw.decode("utf-8-sig").splitlines():
                if re.match(r"^#{1,6}\s+",line):
                    if group:parts.append(Part("\n".join(group),None,heading))
                    heading=re.sub(r"^#+\s+","",line).strip()[:200];group=[]
                group.append(line)
            if group:parts.append(Part("\n".join(group),None,heading))
        else:parts=[Part(raw.decode("utf-8-sig"))]
    except RAGFailure:raise
    except Exception:raise RAGFailure("extraction_failed","Unable to extract text from this file.") from None
    clean=[Part(normalize(p.text),p.page,normalize(p.section)[:200] if p.section else None) for p in parts]
    clean=[p for p in clean if p.text]
    if not clean:raise RAGFailure("no_text","No extractable text. Scanned PDFs need OCR before upload.")
    if sum(len(p.text) for p in clean)>MAX_TEXT:raise RAGFailure("text_limit","Extracted text exceeds 600,000 characters.")
    return clean

def split_parts(parts:list[Part],settings:ChunkSettings):
    output=[]
    for part in parts:
        s=part.text;start=0
        while start<len(s):
            end=min(len(s),start+settings.chunk_size)
            if settings.strategy in {"recursive","document"} and end<len(s):
                floor=start+int(settings.chunk_size*.55)
                for sep in ("\n\n","\n",". "," "):
                    # Document-aware mode prefers whole paragraphs even if shorter than recursive chunks.
                    minimum=max(start+settings.overlap+1,start+int(settings.chunk_size*.25)) if settings.strategy=="document" and sep in {"\n\n","\n"} else floor
                    boundary=s.rfind(sep,minimum,end)
                    if boundary!=-1:
                        end=boundary+len(sep);break
            segment=s[start:end].strip()
            if segment:output.append({"text":segment,"page":part.page,"section":part.section,"start_char":start,"end_char":end})
            if len(output)>MAX_CHUNKS:raise RAGFailure("chunk_limit","Document produces too many chunks. Use a larger chunk size.")
            if end>=len(s):break
            start=max(start+1,end-settings.overlap)
    return output
