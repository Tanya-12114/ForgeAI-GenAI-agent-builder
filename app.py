"""ForgeAI web UI (Streamlit host).

The interface is the page in webui/page.html (HTML, CSS and JS). Streamlit is used only as the hosting shell:

  * the page is mounted full-screen as a Streamlit custom component (an iframe);
  * every `/api/...` call the page makes is passed to Python through the component's setComponentValue channel and
    answered by `webui.backend.route()`;
  * the factory itself (`forgeai/`) stays stdlib-only and never imports Streamlit.

Run locally:   streamlit run app.py
Hosting:       Hugging Face Spaces (sdk: streamlit, see README front matter), Streamlit Community Cloud (main file app.py),
               or Render (render.yaml). See HOSTING.md.
"""
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import streamlit as st
import streamlit.components.v1 as components

from webui import backend as forge_ui

ROOT = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("FORGE_RUNS_DIR", ROOT / "runs"))
MAX_SECONDS = int(os.environ.get("FORGE_MAX_SECONDS", "900"))      # per-build wall-clock budget (shared hosts are small)
MAX_CALLS = int(os.environ.get("FORGE_MAX_LLM_CALLS", "400"))

# Streamlit Cloud keeps keys in "Secrets"; expose them to the factory as environment variables.
for _k in ("GROQ_API_KEY", "GROQ_API_BASE", "FORGE_GROQ_MODEL", "OLLAMA_HOST"):
    try:
        if _k in st.secrets and not os.environ.get(_k):
            os.environ[_k] = str(st.secrets[_k])
    except Exception:                                                # no secrets file: fine
        pass

# Point the shared backend at this deployment (done once; the module is cached across Streamlit reruns).
forge_ui.ROOT = ROOT
forge_ui.RUNS_DIR = RUNS
forge_ui.SANDBOX_DOCS = True            # hosted: builds may only read folders inside the project, never arbitrary server paths
forge_ui.LIMITS = {"max_calls": MAX_CALLS, "max_seconds": MAX_SECONDS,
                   "max_iters": int(os.environ.get("FORGE_MAX_ITERS", "2")), "n_cases": int(os.environ.get("FORGE_N_CASES", "20"))}

st.set_page_config(page_title="ForgeAI", page_icon="🛠️", layout="wide", initial_sidebar_state="collapsed")

# ----------------------------------------------------------------------------------------------- bridge
# Replaces the page's fetch() helper with a request/response channel over the Streamlit component protocol.
# Requests are serialised (one in flight); a response is matched to its request by id.
BRIDGE_JS = r"""
const ST=(m)=>window.parent.postMessage(Object.assign({isStreamlitMessage:true,apiVersion:1},m),"*");
let _seq=0,_chain=Promise.resolve(),_wait=null;
function J(u,o){
  return new Promise((resolve)=>{
    _chain=_chain.then(()=>new Promise((done)=>{
      const url=new URL(u,"http://x"),query={};
      url.searchParams.forEach((v,k)=>{(query[k]=query[k]||[]).push(v)});
      const id=(++_seq)+":"+Date.now();
      _wait={id,resolve,done};
      ST({type:"streamlit:setComponentValue",dataType:"json",
          value:{id,method:(o&&o.method)||"GET",path:url.pathname,query,body:(o&&o.body)?JSON.parse(o.body):null}});
    }));
  });
}
window.addEventListener("message",(e)=>{
  if(!e.data||e.data.type!=="streamlit:render")return;
  const r=(e.data.args||{}).response;
  if(r&&_wait&&r.id===_wait.id){const w=_wait;_wait=null;w.resolve(r.result);w.done();}
});
ST({type:"streamlit:componentReady"});
ST({type:"streamlit:setFrameHeight",height:window.innerHeight||800});
"""

ORIGINAL_J = 'const $=id=>document.getElementById(id),J=async(u,o)=>(await fetch(u,o)).json();'


@st.cache_resource(show_spinner=False)
def _component():
    """Build the component folder from webui/page.html."""
    page = (ROOT / "webui" / "page.html").read_text(encoding="utf-8")
    if ORIGINAL_J not in page:
        raise RuntimeError("webui/page.html changed: update ORIGINAL_J in app.py (the fetch helper line).")
    page = page.replace(ORIGINAL_J, "const $=id=>document.getElementById(id);\n" + BRIDGE_JS)
    d = Path(tempfile.gettempdir()) / ("forgeai_component_" + hashlib.sha1(page.encode()).hexdigest()[:12])
    d.mkdir(exist_ok=True)
    (d / "index.html").write_text(page, encoding="utf-8")
    return components.declare_component("forgeai_ui", path=str(d))


def handle(req):
    try:
        out = forge_ui.route(req["method"], req["path"], req.get("query"), req.get("body"))
        if isinstance(out, tuple):
            out = {"error": "not found"}
        return out if out is not None else {"error": f"not found: {req['path']}"}
    except Exception as e:                                           # never leave a hosted session hanging
        return {"error": str(e)}


# ----------------------------------------------------------------------------------------------- chrome off, page full-screen
st.markdown("""
<style>
header, footer, #MainMenu, [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"],
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stHeader"] {display:none!important}
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], .main, .block-container,
[data-testid="stMainBlockContainer"] {padding:0!important;margin:0!important;max-width:none!important;background:transparent!important;overflow:hidden!important}
[data-testid="stVerticalBlock"] {gap:0!important}
iframe[title*="forgeai_ui"] {position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important;border:0!important;z-index:1000}
[data-testid="stElementContainer"]:has(iframe[title*="forgeai_ui"]) {position:static!important;height:0!important}
</style>""", unsafe_allow_html=True)

req = _component()(response=st.session_state.get("forge_resp"), key="forgeai_ui", default=None)
if req and req.get("id") != st.session_state.get("forge_handled"):
    st.session_state["forge_handled"] = req["id"]
    st.session_state["forge_resp"] = {"id": req["id"], "result": handle(req)}
    st.rerun()
