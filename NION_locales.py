r"""Desde la raíz de NION en PowerShell: .\.venv\Scripts\python.exe -X utf8 NION_locales.py "ruta del juego" """
import sys, json, zipfile, hashlib, re
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def main():
    if len(sys.argv)!=2:
        raise ValueError("Indica la carpeta del juego como argumento.")
    if not Path("nion/ct2_multi.py").is_file():
        raise ValueError("Abre PowerShell dentro del repositorio NION con ct2-multi.")
    sys.path.insert(0,str(Path.cwd()))
    from nion.engine import get_engine
    from nion.glossary import load_glossary, glossary_terms
    from nion.pipeline import render, translate_pending, pending_texts
    from nion.codes import needs_translation, names_preserved
    from nion.quality import inspect
    from nion.memory import Memory
    root=Path(sys.argv[1]).resolve()
    loc=root/"locales"
    config=read(loc/"languages.json")
    source=read(loc/"zh.json")
    if not isinstance(source,dict) or not source or not all(isinstance(v,str) for v in source.values()):
        raise ValueError("El formato de zh.json no coincide con el diccionario esperado.")
    if not isinstance(config,list) or not all(isinstance(r,dict) for r in config):
        raise ValueError("Formato inesperado en languages.json.")
    if any(p.get("code")=="es" for p in config) or (loc/"es.json").exists():
        print("AVISO. Ya existe español en el juego. Se genera un ZIP aparte. Respalda antes de instalar.")
    config=[p for p in config if p.get("code")!="es"]
    config.append(dict(code="es",label="Español",optionLabel="Idioma",file="locales/es.json",isCJK=False))
    out=root.parent/"NION_Velgard_v04_ES"
    out.mkdir(exist_ok=True)
    ident=hashlib.sha256(json.dumps(list(source),ensure_ascii=False).encode()).hexdigest()[:12]
    memory=Memory(str(out/f"nion_memory_locales_es_{ident}.json"))
    glossary=load_glossary()
    names=glossary_terms(glossary)
    entries=[SimpleNamespace(text=s) for s in source]
    engine=get_engine("ct2-multi")
    pending=pending_texts(entries,memory,names,glossary)
    print("Entradas de locales",len(entries),"• Pendientes",len(pending))
    print("Memoria de esta versión",memory.path)
    if pending:
        print("Comprobando el modelo local de NION…")
        engine.translate_batch(["The bridge is closed."],"en","es")
        sample=[SimpleNamespace(text=s) for s in pending if len(s)>12][:5]
        translate_pending(sample,memory,engine,"en","es",protected_terms=names,glossary=glossary)
        for row in sample:
            print(repr(row.text),"→",repr(render(row.text,memory,names,glossary)))
        if input("¿Continuar con el resto y preparar el ZIP? [s/N] ").strip().lower() not in ("s","si","sí"):
            print("Muestra guardada en la memoria. Repite el comando para reanudar.")
            return
        translate_pending(entries,memory,engine,"en","es",protected_terms=names,glossary=glossary)
    result={}
    review=[]
    fallback=0
    for s in source:
        val=render(s,memory,names,glossary) if needs_translation(s) else s
        issues=inspect(s,val,target_lang="es") if needs_translation(s) else []
        if val is None or re.findall(r"\r\n|\r|\n",s)!=re.findall(r"\r\n|\r|\n",val or ""):
            issues.append("pendiente_o_saltos")
        if val and not names_preserved(s,val,names):
            issues.append("nombre")
        if val and re.findall(r"\d+",s)!=re.findall(r"\d+",val):
            issues.append("cifras")
        blocked=bool(set(issues)-{"sin_cambios_revisar"})
        if issues:
            review.append(dict(original=s,propuesta=val,motivos=issues,conservado_en_ingles=blocked))
        if blocked:
            fallback+=1
        result[s]=s if blocked else val
    if not any(s!=v for s,v in result.items()):
        raise ValueError("No se generaron traducciones. Revisa los errores del motor.")
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    report=out/f"Revision_{stamp}.json"
    report.write_text(json.dumps(review,ensure_ascii=False,indent=2),encoding="utf-8")
    patch=out/f"Velgard_v04_ES_{'BORRADOR' if review else 'NION'}_{stamp}.zip"
    with zipfile.ZipFile(patch,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for name,obj in (("languages",config),("es",result)):
            z.writestr(f"locales/{name}.json",json.dumps(obj,ensure_ascii=False,indent=2))
    with zipfile.ZipFile(patch) as z:
        if z.testzip() or list(json.loads(z.read("locales/es.json")))!=list(source) or json.loads(z.read("locales/languages.json"))!=config:
            raise ValueError("El ZIP no pasó los controles.")
    print("Entradas con cambios",sum(s!=v for s,v in result.items()))
    print("Para revisar",len(review),"• Originales conservados por alertas",fallback)
    print("Informe",report)
    print("Parche",patch)
    print("El juego sigue intacto. Comprueba el parche en una copia del juego antes de usarlo.")
if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Proceso detenido. Repite el comando para retomar lo guardado.")
    except Exception as exc:
        print("ERROR:",exc)
        sys.exit(1)
