"""Install the v0.7 code on an existing local AccessIQ project, preserving user data."""
import argparse,datetime,shutil
from pathlib import Path
SOURCE=Path(__file__).resolve().parent
FILES=["src/workbench.py","src/quality_checks.py","prompts/extraction_v07.txt","dashboard/web/index.html","tests/test_quality_v07.py"]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("project",type=Path,help="Existing AccessIQ project root (stop server first)")
args=parser.parse_args()
target=args.project.resolve()
if target==SOURCE or not (target/"dashboard/server.py").is_file() or not (target/"src/workbench.py").is_file() or not (target/"data/document_manifest/appraisals.csv").is_file():parser.error("Select the existing AccessIQ project root, not the release folder")
for f in FILES:
    if not (SOURCE/f).is_file():parser.error("Release incomplete: "+f)
backup=target/".accessiq-backups"/datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
for f in FILES:
    t=target/f
    if t.is_file():
        b=backup/f;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(t,b)
for f in FILES:
    t=target/f;t.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(SOURCE/f,t)
print("AccessIQ v0.7 code installed. Existing data, manifest, runs and reviews are unchanged.")
print("Previous code backed up to",backup)
print("Restart the server in the existing project terminal: python -m dashboard.server")
