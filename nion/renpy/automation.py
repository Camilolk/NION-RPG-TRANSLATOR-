"""Trusted Windows Ren'Py project to translated APK orchestration."""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from .detector import detect_renpy
from .archives import inspect_archive
from .decompiler import decompile_scripts
from .sdk import generate_templates
from .pipeline import translate_templates
from .android_config import configure_android
from .android import build_apk

def separate(source, work):
    if source == work or source in work.parents or work in source.parents:
        raise ValueError("Workspace and source must be separate")

def run(source, work, sdk, *, name, package, version, target="es",
        src="en", strategy="quality", batch=64, repair_limit=500,
        glossary=None, rpa_tool=None, unrpyc_tool=None, signing_dir=None,
        orientation="sensorLandscape", trusted=False, resume=False):
    if not trusted:
        raise ValueError("Only explicitly trusted and authorized projects are supported")
    source,work,sdk = (Path(p).resolve() for p in (source,work,sdk))
    separate(source,work)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*",target):
        raise ValueError("Invalid target language")
    if not detect_renpy(source):
        raise ValueError("Not a RenPy project")
    if not signing_dir:
        raise ValueError("Provide your own signing directory")
    signing_dir = Path(signing_dir).resolve()
    for key in ("android.keystore","bundle.keystore"):
        if not (signing_dir/key).is_file():
            raise FileNotFoundError(signing_dir/key)
    for p in (sdk/"renpy.py",sdk/"lib/py3-windows-x86_64/python.exe",sdk/"rapt",sdk/"launcher"):
        if not p.exists():
            raise FileNotFoundError(p)
    config = dict(source=str(source),sdk=str(sdk),name=name,package=package,
        version=version,target=target,src=src,strategy=strategy,batch=batch,
        repair_limit=repair_limit,glossary=str(Path(glossary).resolve()) if glossary else None,
        rpa_tool=str(Path(rpa_tool).resolve()) if rpa_tool else None,
        unrpyc_tool=str(Path(unrpyc_tool).resolve()) if unrpyc_tool else None,
        signing_dir=str(signing_dir),orientation=orientation)
    state_path = work/"state.json"
    if resume:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state["config"] != config:
            raise ValueError("Resume configuration differs; use a new workspace")
    else:
        work.mkdir(parents=True,exist_ok=False)
        state = {"config":config,"completed":[]}
    def save():
        tmp = state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state,indent=2,ensure_ascii=False),encoding="utf-8")
        tmp.replace(state_path)
    def stage(label, action):
        if label in state["completed"]:
            print("SKIP",label,flush=True)
            return
        print("START",label,flush=True)
        state["active"] = label
        state.pop("error",None)
        save()
        try:
            state[label] = action()
        except Exception as exc:
            state["error"] = str(exc)
            save()
            raise
        state["completed"].append(label)
        state.pop("active",None)
        save()
        print("DONE",label,flush=True)
    project = work/"project"
    game = project/"game"
    language = "nion_auto_"+target
    templates = game/"tl"/language
    translated = work/"translated"
    apk_dir = work/"apk"
    def copy():
        if project.exists():
            raise RuntimeError("Partial project copy exists; use a fresh workspace")
        shutil.copytree(source/"game",game,ignore=shutil.ignore_patterns("cache","saves","__pycache__"))
        for filename in ("android-icon_background.png","android-icon_foreground.png","android-presplash.jpg","android-presplash.png"):
            if (source/filename).is_file():
                shutil.copy2(source/filename,project/filename)
        return detect_renpy(project)
    def recover():
        # Extract only script-bearing archives into isolated staging directories.
        for i,archive in enumerate(sorted(game.glob("*.rpa"))):
            if not config["rpa_tool"]:
                raise ValueError("RPA archives require --rpa-tool")
            info = inspect_archive(archive,config["rpa_tool"])
            if not (info["original_scripts"] or info["compiled_scripts"]):
                continue
            dest = work/f"archive_{i}"
            if dest.exists():
                raise RuntimeError("Partial archive staging exists; use a fresh workspace")
            dest.mkdir()
            subprocess.run([sys.executable,config["rpa_tool"],"-x","-o",str(dest),str(archive)],check=True,timeout=600)
            for p in sorted(dest.rglob("*")):
                if p.is_file() and p.suffix.lower() in (".rpy",".rpyc"):
                    out = game/p.relative_to(dest)
                    if out.exists():
                        if out.read_bytes()!=p.read_bytes():
                            raise RuntimeError(f"Conflicting script: {out}")
                    else:
                        out.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copy2(p,out)
        pending = [p for p in game.rglob("*.rpyc") if not p.with_suffix(".rpy").is_file()]
        if pending:
            if not config["unrpyc_tool"]:
                raise ValueError("Compiled scripts require --unrpyc-tool")
            report = decompile_scripts(game,config["unrpyc_tool"])
            if not report["complete"]:
                raise RuntimeError("Incomplete script recovery: "+str(report["missing"]))
            return report
        return {"complete":True}
    def generate():
        report = generate_templates(project,sdk,language,trusted=True)
        if not report["types"].get("dialogue"):
            raise RuntimeError("No dialogue extracted; refusing interface-only translation")
        return report
    def translate():
        translate_templates(templates,translated,work/"memory.json",
            "ct2-multi",src,target,batch,strategy,config["glossary"],repair_limit)
        return {"output":str(translated)}
    def install():
        if not translated.is_dir():
            raise FileNotFoundError(translated)
        shutil.copytree(translated,templates,dirs_exist_ok=True,ignore=shutil.ignore_patterns("nion_quality_report.json"))
        marker = game/"nion_auto_language.rpy"
        content = 'define config.language = '+json.dumps(language)+'\n'
        if marker.exists() and marker.read_text(encoding="utf-8")!=content:
            raise RuntimeError("Language marker collision")
        marker.write_text(content,encoding="utf-8")
        return {"language":language}
    def configure():
        cfg = project/"android.json"
        if cfg.exists():
            raise RuntimeError("Existing Android config in workspace; inspect before retry")
        result = configure_android(project,name,package,version,orientation)
        for key in ("android.keystore","bundle.keystore"):
            shutil.copy2(signing_dir/key,project/key)
        return {"package":result["package"]}
    def lint():
        result = subprocess.run([str(sdk/"lib/py3-windows-x86_64/python.exe"),str(sdk/"renpy.py"),str(project),"lint"],cwd=sdk,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=600)
        (work/"lint.log").write_text(result.stdout+"\n"+result.stderr,encoding="utf-8")
        if result.returncode:
            raise RuntimeError("RenPy lint failed; inspect lint.log")
        return {"exit_code":result.returncode,"log":str(work/"lint.log")}
    save()
    for label,action in [("copy",copy),("recover",recover),("templates",generate),
        ("translate",translate),("install",install),("lint",lint),("configure",configure),
        ("apk",lambda:build_apk(project,sdk,apk_dir,trusted=True))]:
        stage(label,action)
    return state

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("work")
    p.add_argument("--sdk",required=True)
    for arg in ("name","package","version","signing-dir"):
        p.add_argument("--"+arg,required=True)
    p.add_argument("--target",default="es")
    p.add_argument("--src",default="en")
    p.add_argument("--strategy",choices=["segmented","hybrid","dynamic","dynamic-fast","quality"],default="quality")
    p.add_argument("--batch",type=int,default=64)
    p.add_argument("--repair-limit",type=int,default=500)
    p.add_argument("--glossary")
    p.add_argument("--rpa-tool")
    p.add_argument("--unrpyc-tool")
    p.add_argument("--orientation",choices=["sensorLandscape","sensorPortrait","sensor"],default="sensorLandscape")
    p.add_argument("--trusted",action="store_true")
    p.add_argument("--resume",action="store_true")
    print(json.dumps(run(**vars(p.parse_args())),indent=2,ensure_ascii=False))

if __name__=="__main__":
    main()
