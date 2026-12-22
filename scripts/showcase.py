"""독립된 시연 ERPNext + 직원별 사내 화면. 회사 ERP와 개발용 .env를 사용하지 않는다."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from urllib.parse import quote
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / 'frontend'
COMPOSE = ROOT / 'deploy' / 'showcase' / 'compose.yaml'
PROJECT = 'erp-copilot-showcase'
ERP_URL = 'http://127.0.0.1:18348'
WEB_URL = 'http://127.0.0.1:18250'
API_URL = 'http://127.0.0.1:18249'
ACCOUNTS = {
    'design': ('설계', 'Item Manager'),
    'production': ('생산', 'Manufacturing User', 'Stock User'),
    'buy': ('구매', 'Purchase User'),
    'sales': ('영업', 'Sales User'),
    'quality': ('품질', 'Item Manager', 'Stock User'),
    'manager': ('품질', 'Item Manager', 'Stock User', 'Quality Manager'),
    'lead': ('생산', 'Manufacturing User', 'Item Manager', 'System Manager'),
}
TEAMS = sorted({'시연 ' + value[0] for value in ACCOUNTS.values()})


def local_state():
    state = Path.home() / '.erp-copilot-showcase'
    if state.is_symlink():
        raise RuntimeError('시연 설정 폴더에 심볼릭 링크를 사용하지 마세요.')
    state = state.resolve()
    if state.is_relative_to(ROOT):
        raise RuntimeError('시연 설정은 프로젝트 밖의 사용자 폴더에 저장하세요.')
    state.mkdir(mode=0o700, exist_ok=True)
    if os.name != 'nt' and (state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077):
        raise RuntimeError('시연 설정 폴더는 본인만 사용할 수 있게 설정하세요.')
    return state


def materialize(path, keys):
    """시연 계정만 사용한다. 암호는 최초 생성한 로컬 파일에만 둔다."""
    if not path.exists():
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf8') as f:
            json.dump({key: 'T8!' + secrets.token_urlsafe(18) for key in keys}, f)
    if path.is_symlink() or (os.name != 'nt' and (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077)):
        raise RuntimeError('시연용 계정 파일 권한을 확인하세요.')
    data = json.loads(path.read_text(encoding='utf8'))
    if set(data) != set(keys) or not all(isinstance(v, str) and v for v in data.values()):
        raise RuntimeError('시연용 계정 파일이 올바르지 않습니다.')
    return data


def environment():
    # 호스트의 운영 ERP 주소, DB, 부서, 프런트엔드 및 모델 설정을 가져오지 않는다.
    return {k: v for k, v in os.environ.items() if not k.upper().startswith((
        'ERP_', 'COMPOSE_', 'COPILOT_', 'VITE_', 'AUTH_', 'LLM_', 'DATABASE_URL',
        'APPROVER_ROLES', 'CORS_ORIGINS', 'SHOWCASE_', 'PYTHONPATH', 'COMPOSE_FILE', 'DOCLING', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
        'DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS',
    ))}


def local_docker():
    result = subprocess.run(['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'],
                            env=environment(), text=True, capture_output=True, timeout=20)
    if result.returncode or not result.stdout.strip().startswith(('unix://', 'npipe://')):
        raise RuntimeError('시연 ERP에는 로컬 Docker Desktop 또는 로컬 소켓이 필요합니다.')


def compose(config, *args, initialize=False):
    env = dict(environment(), SHOWCASE_DB=config['db'])
    if initialize:
        env['SHOWCASE_ADMIN'] = config['admin']
    command = ['docker', 'compose', '--project-name', PROJECT, '--env-file', os.devnull,
               '--file', str(COMPOSE), *args]
    result = subprocess.run(command, cwd=COMPOSE.parent, env=env, capture_output=True, text=True, timeout=900)
    if result.returncode:
        # 설치 실패에도 CLI 인자나 환경변수는 표시하지 않는다.
        raise RuntimeError(f'시연용 Docker {args[0]} 실패. Docker Desktop, 이미지 및 18348 포트를 확인하세요.')
    return result.stdout.strip()


def start_erp(config):
    print('시연용 ERPNext를 준비합니다. 기존 ERP에는 접속하지 않습니다.', flush=True)
    compose(config, 'up', '-d', 'backend')
    bootstrap = """
set -eu
ls -1 apps > sites/apps.txt
bench set-config -g db_host db
bench set-config -g db_port 3306 --parse
bench set-config -g redis_cache redis://redis:6379/0
bench set-config -g redis_queue redis://redis:6379/1
bench set-config -g redis_socketio redis://redis:6379/2
bench set-config -g pause_scheduler 1 --parse
bench set-config -g mute_emails 1 --parse
if [ ! -f sites/frontend/site_config.json ]; then
  bench new-site frontend --db-root-password "$SHOWCASE_DB" --admin-password "$SHOWCASE_ADMIN" --mariadb-user-host-login-scope '%' --set-default --install-app erpnext
fi
bench --site frontend clear-cache
"""
    compose(config, 'exec', '-T', '-e', 'SHOWCASE_DB', '-e', 'SHOWCASE_ADMIN',
            'backend', 'sh', '-c', bootstrap, initialize=True)
    compose(config, 'up', '-d', 'web')
    if compose(config, 'port', 'web', '8080') != ERP_URL.removeprefix('http://'):
        raise RuntimeError('격리된 시연용 ERP의 주소를 확인할 수 없습니다.')


def session(username, password):
    import requests
    s = requests.Session()
    s.trust_env = False
    response = s.post(ERP_URL + '/api/method/login', data={'usr': username, 'pwd': password}, timeout=30,
                      allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError('시연용 ERP의 계정과 전용 저장소 상태를 확인하세요.')
    return s


def populate(config, state):
    import requests
    from importlib import import_module
    deadline = time.monotonic() + 120
    with requests.Session() as probe:
        probe.trust_env = False
        while time.monotonic() < deadline:
            try:
                if probe.get(ERP_URL+'/api/method/ping', timeout=3, allow_redirects=False).status_code == 200:
                    break
            except requests.RequestException:
                pass
            time.sleep(2)
        else:
            raise RuntimeError('시연 ERP 시작을 확인하지 못했습니다.')
    with session('Administrator', config['admin']) as admin:
        sys.path.insert(0, str(ROOT/'erp'))
        # setup_wizard만 호출하므로 회사 환경파일을 읽거나 갱신하지 않는다.
        wizard = import_module('setup_site')
        wizard.URL = ERP_URL
        wizard.s = admin
        try:
            wizard.setup_wizard(config['admin'])
        except SystemExit:
            raise RuntimeError('시연용 가상 회사 설정을 완료하지 못했습니다.') from None
    marker = state/'sample-ready'
    if marker.is_file():
        return
    env = dict(environment(), PYTHON_DOTENV_DISABLED='1', ERP_URL=ERP_URL, ERP_USER='Administrator', ERP_PASSWORD=config['admin'])
    for args in [[], ['--history'], ['--docs'], ['--full']]:
        print('가상 문서를 생성합니다.', *args, flush=True)
        run = subprocess.run([sys.executable, str(ROOT/'erp/seed/seed_erpnext.py'), *args],
                             cwd=ROOT, text=True, capture_output=True, env=env, timeout=900)
        if run.returncode:
            raise RuntimeError('가상 데이터 입력 실패. ERPNext 설치와 시연용 의존성을 확인하세요.')
        if any(line.startswith('ERROR') for line in run.stdout.splitlines()):
            raise RuntimeError(f'가상 문서 생성 중 오류가 있습니다. 단계 {args or ["기본"]}')
    with session('Administrator', config['admin']) as admin:
        verify_samples(admin)
    marker.touch()


def employee(key):
    return f'eta-{key}@example.com'


def erp(client, kind, *, name='', create=None, **filters):
    endpoint = ERP_URL + '/api/resource/' + quote(kind)
    if name:
        endpoint += '/' + quote(name, safe='')
    if create is not None:
        result = client.post(endpoint, json=create, timeout=30, allow_redirects=False)
    else:
        params = {} if name else {'filters': json.dumps(filters), 'order_by': 'creation asc'}
        result = client.get(endpoint, params=params, timeout=30, allow_redirects=False)
    if result.status_code not in (200, 201):
        raise RuntimeError(f'시연 ERP의 {kind} 문서 처리에 실패했습니다. ({result.status_code})')
    return result.json()['data']


def verify_samples(admin):
    if erp(admin, 'Company') != [{'name': 'ETA Robotics'}]:
        raise RuntimeError('가상 회사 전용 ERP를 확인하세요.')
    for number in ('R-2411-07', 'R-2412-03'):
        if erp(admin, 'Batch', name=number).get('item') != 'RD-80':
            raise RuntimeError('시연 LOT 문서를 확인하세요.')


def create_people(admin, passwords):
    for team in TEAMS:
        if not erp(admin, 'Role', role_name=team):
            erp(admin, 'Role', create={'role_name': team, 'desk_access': 1})
    for key, (team, *roles) in ACCOUNTS.items():
        uid = employee(key)
        title = {'lead': '책임자', 'quality': '등록자', 'manager': '승인자'}.get(key, '담당자')
        assigned = {'시연 ' + team, *roles}
        if not erp(admin, 'User', email=uid):
            erp(admin, 'User', create={
                'email': uid, 'enabled': 1, 'first_name': f'시연 {team} {title}', 'user_type': 'System User',
                'send_welcome_email': 0, 'new_password': passwords[key],
                'roles': [{'role': role} for role in sorted(assigned)],
            })
        user = erp(admin, 'User', name=uid)
        if not user['enabled'] or not assigned.issubset({r['role'] for r in user['roles']}):
            raise RuntimeError(f'{team} {title} 계정 상태와 권한을 확인하세요.')


def initial_tasks(admin, passwords):
    def submitted(kind, **filters):
        records = erp(admin, kind, docstatus=1, **filters)
        if not records:
            raise RuntimeError(f'시연 {kind} 문서가 없습니다.')
        return erp(admin, kind, name=records[0]['name'])

    po = submitted('Purchase Order')
    pr = submitted('Purchase Receipt')
    wo = submitted('Work Order', production_item='JM-3')
    dn = submitted('Delivery Note', customer='한강정밀기계(가상)')
    qi = submitted('Quality Inspection', item_code='RD-80')
    today = date.today()

    def day(offset=0):
        return str(today + timedelta(days=offset))

    tasks = [
        ('design', 'production', 'Item', 'JM-3', -1),
        ('production', 'buy', 'Purchase Order', po['name'], 1),
        ('buy', 'manager', 'Purchase Order', po['name'], 0),
        ('production', 'sales', 'Delivery Note', dn['name'], 2),
        ('design', 'lead', 'Work Order', wo['name'], 0),
        ('sales', 'design', 'Item', 'JM-3', 2),
        ('buy', 'quality', 'Purchase Order', po['name'], 0),
        ('production', 'manager', 'Quality Inspection', qi['name'], -2),
    ]
    for sender, receiver, kind, number, offset in tasks:
        assignment = dict(allocated_to=employee(receiver), assigned_by=employee(sender),
                          reference_type=kind, reference_name=number)
        if erp(admin, 'ToDo', **assignment):
            continue
        with session(employee(sender), passwords[sender]) as source:
            doc = erp(source, 'ToDo', create=dict(**assignment, status='Open', date=day(offset),
                      priority='High' if offset < 0 or receiver == 'lead' else 'Medium',
                      description='시연 업무 검토'))
            if any(doc.get(k) != v for k, v in assignment.items()):
                raise RuntimeError('배정 담당자와 원본 문서가 일치하지 않습니다.')

    def draft(key, kind, **payload):
        existing = erp(admin, kind, owner=employee(key), docstatus=0)
        if existing:
            return existing[0]['name']
        with session(employee(key), passwords[key]) as account:
            doc = erp(account, kind, create=payload)
            if doc['owner'] != employee(key) or doc['docstatus'] != 0:
                raise RuntimeError(f'{kind} 초안 상태를 확인하세요.')
            return doc['name']

    def lines(doc, qty, **fields):
        return [dict(item_code=row['item_code'], qty=qty, rate=row['rate'], warehouse=row['warehouse'],
                     uom=row['uom'], **fields) for row in doc['items']]

    draft('buy', 'Purchase Order', company=po['company'], supplier=po['supplier'], transaction_date=day(),
          schedule_date=day(5), items=lines(po, 7, schedule_date=day(5)))
    keys = 'production_item bom_no company wip_warehouse fg_warehouse source_warehouse skip_transfer use_multi_level_bom'
    draft('production', 'Work Order', **{k: wo.get(k) for k in keys.split()}, qty=2,
          planned_start_date=day(1) + ' 09:00:00', planned_end_date=day(3) + ' 18:00:00')
    draft('sales', 'Delivery Note', company=dn['company'], customer=dn['customer'], posting_date=day(),
          items=lines(dn, 1))
    number = draft('manager', 'Purchase Receipt', company=pr['company'], supplier=pr['supplier'],
                   posting_date=day(), items=lines(pr, 5))
    draft('manager', 'Quality Inspection', inspection_type='Incoming', reference_type='Purchase Receipt',
          reference_name=number, item_code='RD-80', report_date=day(), sample_size=1,
          inspected_by=employee('manager'), remarks='시연용 입고 검사 준비 · 측정 전')


def prepare(state, config):
    start_erp(config)
    populate(config, state)
    with session('Administrator', config['admin']) as admin:
        verify_samples(admin)
        passwords = materialize(state/'credentials-showcase.json', ACCOUNTS)
        create_people(admin, passwords)
        marker = state/'work-ready'
        if not marker.exists():
            initial_tasks(admin, passwords)
            marker.touch()
    print('가상 회사 5개 부서와 7개 계정이 준비되었습니다.', flush=True)


def check_ports():
    for port in (18249, 18250):
        with socket.socket() as probe:
            # 재시작 직후 남은 TIME_WAIT 소켓은 실행 중인 리스너가 아니다.
            if os.name != 'nt':
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', port))
            except OSError:
                raise RuntimeError(f'{port} 포트가 사용 중입니다. 켜져 있는 시연 화면을 먼저 확인하세요.') from None


def wait_ready(process, address, *, check_api=False):
    import requests
    with requests.Session() as probe:
        probe.trust_env = False
        for _ in range(100):
            if process.poll() is not None:
                break
            try:
                r = probe.get(address, timeout=1, allow_redirects=False)
                if r.status_code == 200 and (not check_api or r.json().get('showcase') is True):
                    return
            except (ValueError, requests.RequestException):
                pass
            time.sleep(.4)
    raise RuntimeError('시연 화면을 시작하지 못했습니다. 의존성과 포트 사용 상태를 확인하세요.')


def open_page():
    import webbrowser
    webbrowser.open(WEB_URL + '/')


def already_running():
    import requests
    try:
        with requests.Session() as client:
            client.trust_env = False
            response = client.get(WEB_URL + '/api/auth/mode', allow_redirects=False, timeout=2)
            mode = response.json() if response.status_code == 200 else {}
            return (isinstance(mode, dict) and mode.get('showcase') is True and
                    mode.get('environment') == 'production' and mode.get('mode') == 'erpnext')
    except (requests.RequestException, ValueError):
        return False


def local_model():
    # 로컬에 이미 설치된 검증 모델만 사용한다. 다운로드나 원격 서버 연결은 하지 않는다.
    import requests
    try:
        with requests.Session() as client:
            client.trust_env = False
            response = client.get('http://127.0.0.1:11434/api/tags', allow_redirects=False, timeout=2)
            models = response.json()['models'] if response.status_code == 200 else []
            return any(entry.get('name') == 'qwen3.5:4b' for entry in models)
    except (requests.RequestException, ValueError, AttributeError, KeyError, TypeError):
        return False


def serve(state, auto_open=False, rules_only=False):
    env = dict(environment(), COPILOT_ENV='production', COPILOT_SHOWCASE='1',
               ERP_URL=ERP_URL, COPILOT_PRODUCTION_DIR=str(state/'internal'), CORS_ORIGINS=WEB_URL,
               COPILOT_TEAM_ROLES=','.join(TEAMS), LLM_MODE='off')
    if not rules_only and local_model():
        env.update(LLM_MODE='auto', LLM_BASE_URL='http://127.0.0.1:11434/v1', LLM_MODEL='qwen3.5:4b')
        print('로컬 Ollama 연결 · qwen3.5:4b · ERP 근거 조회와 규칙 판정 유지', flush=True)
    else:
        print('규칙 기반 검사와 ERP 근거 질문 사용 · 일반 대화 꺼짐', flush=True)
    children = []
    try:
        api = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1',
                                '--port', '18249', '--no-access-log'], cwd=ROOT/'backend', env=env)
        children.append(api)
        wait_ready(api, API_URL + '/auth/mode', check_api=True)
        web = subprocess.Popen(['node', 'showcase.mjs', str(state/'credentials-showcase.json')],
                               cwd=FRONT, env=environment())
        children.append(web)
        wait_ready(web, WEB_URL)
        print(f'부서 선택 화면  {WEB_URL}/  ·  종료 Ctrl+C', flush=True)
        if auto_open:
            open_page()
        while all(p.poll() is None for p in children):
            time.sleep(.5)
        raise RuntimeError('시연 프로그램이 종료됐습니다.')
    finally:
        for process in reversed(children):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def run(command, auto_open=False, rules_only=False):
    os.umask(0o077)
    if command == 'check':
        if not already_running():
            raise RuntimeError('전용 시연 화면을 먼저 실행해 주세요.')
        subprocess.run(['node', 'tests/showcase-ready.mjs'], cwd=FRONT, env=environment(), check=True)
        return
    if command == 'run' and auto_open and not rules_only and already_running():
        open_page()
        return
    local_docker()
    state = local_state()
    file = state/'credentials-db.json'
    if command == 'stop' and not file.is_file():
        raise RuntimeError('이 사용자 계정에서 준비한 시연용 ERP가 없습니다.')
    config = materialize(file, ('db', 'admin'))
    if command in ('stop', 'run', 'prepare'):
        check_ports()
    if command == 'stop':
        compose(config, 'stop')
        print('전용 ERP를 중지했습니다. 가상 데이터는 보존됩니다.')
        return
    if command == 'run':
        npm = shutil.which('npm')
        if not npm or not shutil.which('node') or not (FRONT/'node_modules'/'vite').exists():
            raise RuntimeError('Node.js 설치 후 frontend에서 npm ci를 먼저 실행하세요.')
        frontend_env = dict(environment(), VITE_COMPANY_NAME='ETA 로보틱스 · 시연', VITE_DEFAULT_LOT='R-2412-03',
                            VITE_DEFAULT_ITEM='RA-6', VITE_ERP_URL="")
        subprocess.run([npm, 'run', 'build:showcase'], cwd=FRONT, env=frontend_env, check=True)
    prepare(state, config)
    if command == 'run':
        serve(state, auto_open, rules_only)


def interrupt(*_):
    raise KeyboardInterrupt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', nargs='?', default='run', choices=['run', 'prepare', 'check', 'stop'])
    parser.add_argument('--open', action='store_true', help='시연용 로그인 화면을 기본 브라우저에서 열기')
    parser.add_argument('--rules-only', action='store_true', help='로컬 모델 없이 규칙 기반 검사와 ERP 근거 조회만 사용')
    signal.signal(signal.SIGTERM, interrupt)
    try:
        args = parser.parse_args()
        run(args.command, args.open, args.rules_only)
    except KeyboardInterrupt:
        print('시연 프로그램을 종료합니다. ERP는 별도로 stop 명령으로 중지할 수 있습니다.')
    except RuntimeError as error:
        sys.exit(str(error))
    except (OSError, subprocess.SubprocessError, ImportError, ValueError, KeyError):
        sys.exit('시연 준비에 실패했습니다. Python 패키지, Docker Desktop, Node.js 설치와 로그를 확인하세요.')
