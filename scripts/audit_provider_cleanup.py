"""Inventory retired integration references without reading credentials or binary artifacts."""
import importlib.metadata as metadata
import json
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]
# Tokens are intentionally present here as inspection criteria, never configuration.
PATTERN=re.compile(r'ollama|langchain_ollama|ChatOllama|OllamaLLM|SMARTBPM_LLM_PROVIDER|SMARTBPM_LLM_MODEL|OLLAMA_HOST|localhost:11434|/api/generate|/api/chat|qwen3',re.I)


def audit():
    references=[]
    excluded={'.git','.venv','__pycache__','.pytest_cache','Microsoft','data','.aws','.codex','.agents'}
    for path in ROOT.rglob('*'):
        relative=path.relative_to(ROOT)
        if any(p in excluded for p in relative.parts) or relative.parts[:2]==('outputs','checkpoints') or not path.is_file():continue
        if path.name in ('.env','secrets.toml'):continue
        if path.suffix.lower() not in ('.py','.json','.md','.toml','.yml','.yaml','.txt','.example'):continue
        try:content=path.read_text(encoding='utf-8-sig')
        except (UnicodeError,OSError):continue
        found=sorted(set(x.group(0) for x in PATTERN.finditer(content)))
        if found:
            references.append({'path':relative.as_posix(),'tokens':found,'category':
                'negative regression/inspection criteria' if relative.parts[0] in ('tests','scripts') else
                'historical or current audit documentation' if relative.parts[0]=='docs' else
                'historical audit artifact' if relative.parts[0]=='outputs' else 'active project file'})
    runtime=[r for r in references if r['path'].startswith('src/') or r['path'] in ('.env.example','README.md','requirements.txt','pyproject.toml')]
    installed={}
    for name in ['ollama','langchain-ollama','langchain','langchain-groq','groq']:
        try:installed[name]=metadata.version(name)
        except metadata.PackageNotFoundError:installed[name]=None
    report={'runtime_references':runtime,'remaining_references':references,'installed_provider_packages':installed,
        'requirements_modified':False,'exclusive_dependencies_removed':[],
        'shared_requests_required_by_streamlit':any(s.lower().startswith('requests') for s in metadata.requires('streamlit')),
        'scope':'Project source, scripts, tests, documentation, configuration templates and text reports; VCS history, virtual environment contents, original data, binary assets, recoverable checkpoint and credential files excluded. Installed package metadata inspected separately.',
        'no_runtime_retired_provider_references':not runtime}
    out=ROOT/'outputs/reports/day17_24/provider_cleanup_audit.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'runtime_references':runtime,'remaining_reference_files':len(references),'installed_provider_packages':installed},indent=2))
    assert not runtime
    return report

if __name__=='__main__':audit()
