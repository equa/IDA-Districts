# coding=utf-8
"""Access of the AI assistant (OpenSpec change ai-chat-panel, D1-D3): the anthropic SDK, the API key and the
per-project permission (table public.ai_settings, shared by everyone working on the project database)."""
import getpass
import importlib.metadata
import importlib.util
import os
import sys

# tools that read only the public wiki: allowed in every project
ALWAYS_ALLOWED = ('search_help', 'read_help_page')
# tools that return whatever the AI asks of the project database: only with the project's "Free database queries"
SQL_TOOLS = ('sql_query', 'db_schema')
# providers a project can allow to receive tool results (the chat tab always uses Anthropic)
PROVIDERS = {'anthropic': 'Anthropic (Claude)', 'openai': 'OpenAI (ChatGPT / Codex)'}
AI_SETTINGS_SQL = """CREATE TABLE IF NOT EXISTS public.ai_settings
(
    id integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    allowed boolean NOT NULL DEFAULT false,
    providers text[] NOT NULL DEFAULT '{}',
    disabled_tools text[] NOT NULL DEFAULT '{}',
    read_only boolean NOT NULL DEFAULT true,
    sql_query boolean NOT NULL DEFAULT false,
    changed_by text,
    changed_at timestamp
);"""
AUTH_KEY_USER = 'anthropic'


# ---------------- SDK ----------------
def sdkVersion():
    """version of the installed anthropic package, None when it cannot be imported"""
    # metadata, not an import: importing the SDK takes seconds (thousands of pydantic types) and the tab asks at every refresh
    if importlib.util.find_spec('anthropic') is None:
        return None
    try:
        return importlib.metadata.version('anthropic')
    except Exception:
        return None


def pythonExecutable():
    from ..mcp.bridge import mcpPython
    return mcpPython()


def installArguments():
    """pip arguments of 'Install AI support' (the user site of the QGIS Python: no administrator rights needed)"""
    return ['-m', 'pip', 'install', '--user', '--upgrade', 'anthropic']


def installCommandText():
    return '"{}" {}'.format(pythonExecutable(), ' '.join(installArguments()))


def refreshImportPath():
    """a package installed into the user site while QGIS runs: make the user site importable without a restart"""
    import site
    path = site.getusersitepackages()
    if os.path.isdir(path) and path not in sys.path:
        sys.path.append(path)
    importlib.invalidate_caches()


# ---------------- API key ----------------
def storedApiKey(config):
    """the key stored in the QGIS authentication database (setting ai_auth_id), None without one"""
    auth_id = config.get('ai_auth_id') or ''
    if not auth_id:
        return None
    from qgis.core import QgsApplication, QgsAuthMethodConfig
    cfg = QgsAuthMethodConfig()
    if not QgsApplication.authManager().loadAuthenticationConfig(auth_id, cfg, True):
        return None
    return cfg.config('password') or None


def storeApiKey(config, key):
    """stores the key in the QGIS authentication database and returns its auth_id ('' removes it)"""
    from qgis.core import QgsApplication, QgsAuthMethodConfig
    manager = QgsApplication.authManager()
    auth_id = config.get('ai_auth_id') or ''
    if not key:
        if auth_id:
            manager.removeAuthenticationConfig(auth_id)
        return ''
    cfg = QgsAuthMethodConfig('Basic')
    if auth_id:
        manager.loadAuthenticationConfig(auth_id, cfg, True)
    cfg.setName('Districts Modeler: Anthropic API key')
    cfg.setConfig('username', AUTH_KEY_USER)
    cfg.setConfig('password', key)
    if cfg.id():
        manager.updateAuthenticationConfig(cfg)
    else:
        manager.storeAuthenticationConfig(cfg)
    return cfg.id()


def keySource(config):
    """('settings' | 'environment' | None, key or None): the key of the settings first, else what the SDK finds"""
    key = storedApiKey(config)
    if key:
        return 'settings', key
    if os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN') or os.environ.get('ANTHROPIC_PROFILE'):
        return 'environment', None
    profile = os.path.join(os.path.expanduser('~'), '.config', 'anthropic')
    if os.path.isdir(profile):
        return 'profile', None
    return None, None


def createClient(config):
    import anthropic
    source, key = keySource(config)
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


# ---------------- per-project permission ----------------
def ensureAiSettingsTable(cur):
    """the table in projects created before (upgradeProjectDB): the assistant stays off until allowed. The provider
    list came later: a project allowed before it allowed Anthropic only, as its confirmation said."""
    cur.execute(AI_SETTINGS_SQL)
    cur.execute("""SELECT count(*) AS n FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'ai_settings' AND column_name = 'providers';""")
    if not cur.fetchone()['n']:
        cur.execute("ALTER TABLE public.ai_settings ADD COLUMN providers text[] NOT NULL DEFAULT '{}';")
        cur.execute("UPDATE public.ai_settings SET providers = ARRAY['anthropic'] WHERE allowed;")
    # "Read only" came later still (ai-modelling-jobs J2): an old project starts read only
    cur.execute('ALTER TABLE public.ai_settings ADD COLUMN IF NOT EXISTS read_only boolean NOT NULL DEFAULT true;')
    # free queries (ai-sql-query S7): an old project sends nothing more than before
    cur.execute('ALTER TABLE public.ai_settings ADD COLUMN IF NOT EXISTS sql_query boolean NOT NULL DEFAULT false;')


def emptySettings():
    return {'allowed': False, 'providers': [], 'disabled_tools': [], 'read_only': True, 'sql_query': False, 'changed_by': None,
            'changed_at': None}


def loadAiSettings(cur):
    """{'allowed' (any provider), 'providers', 'disabled_tools', 'changed_by', 'changed_at'}; nothing allowed without
    the table or its row; a table without the provider list (before upgradeProjectDB) reads as Anthropic when allowed"""
    cur.execute("SELECT to_regclass('public.ai_settings') IS NOT NULL AS ok;")
    if not cur.fetchone()['ok']:
        return emptySettings()
    cur.execute('SELECT * FROM public.ai_settings WHERE id = 1;')
    row = cur.fetchone()
    if not row:
        return emptySettings()
    providers = list(row['providers'] or []) if 'providers' in row else (['anthropic'] if row['allowed'] else [])
    providers = [p for p in providers if p in PROVIDERS]
    return {'allowed': bool(providers), 'providers': providers, 'disabled_tools': list(row['disabled_tools'] or []),
            'read_only': row.get('read_only') is not False, 'sql_query': row.get('sql_query') is True, 'changed_by': row['changed_by'], 'changed_at': row['changed_at']}


def saveAiSettings(cur, providers, disabled_tools):
    """providers: the AI providers allowed to receive the tool results of this project (PROVIDERS keys)"""
    ensureAiSettingsTable(cur)
    providers = sorted(p for p in set(providers) if p in PROVIDERS)
    cur.execute("""INSERT INTO public.ai_settings (id, allowed, providers, disabled_tools, changed_by, changed_at) VALUES (1, %s, %s, %s, %s, now())
        ON CONFLICT (id) DO UPDATE SET allowed = EXCLUDED.allowed, providers = EXCLUDED.providers, disabled_tools = EXCLUDED.disabled_tools,
        changed_by = EXCLUDED.changed_by, changed_at = EXCLUDED.changed_at;""",
                (bool(providers), providers, sorted(set(disabled_tools)), currentUser()))


def saveReadOnly(cur, read_only):
    """the project's "Read only" (ai-modelling-jobs J2); a row exists only once the assistant was allowed"""
    ensureAiSettingsTable(cur)
    cur.execute('UPDATE public.ai_settings SET read_only = %s, changed_by = %s, changed_at = now() WHERE id = 1;',
                (bool(read_only), currentUser()))
    return cur.rowcount == 1


def saveSqlQuery(cur, on):
    """the project's "Free database queries" (ai-sql-query S7); a row exists only once the assistant was allowed"""
    ensureAiSettingsTable(cur)
    cur.execute('UPDATE public.ai_settings SET sql_query = %s, changed_by = %s, changed_at = now() WHERE id = 1;',
                (bool(on), currentUser()))
    return cur.rowcount == 1


def isSuperuser(cur):
    """a superuser's query reaches beyond the project's data (server files, password hashes, other sessions)"""
    cur.execute('SELECT rolsuper FROM pg_roles WHERE rolname = current_user;')
    row = cur.fetchone()
    return bool(row and row['rolsuper'])


def providerOfClient(name):
    """the provider an MCP client sends the tool results to, from its clientInfo name; None when unknown"""
    lower = (name or '').lower()
    if 'claude' in lower or 'anthropic' in lower:
        return 'anthropic'
    if any(k in lower for k in ('codex', 'chatgpt', 'openai')):
        return 'openai'
    return None


def providerAllowed(settings, provider):
    """an unknown client may send the data anywhere: only a project that allows every provider lets it in"""
    if provider is None:
        return all(p in settings['providers'] for p in PROVIDERS)
    return provider in settings['providers']


def currentUser():
    try:
        return getpass.getuser()
    except Exception:
        return None


def toolAllowed(settings, name, provider='anthropic', kind='read'):
    if name in ALWAYS_ALLOWED:
        return True
    if kind == 'writes' and settings.get('read_only', True):
        return False
    if name in SQL_TOOLS and not settings.get('sql_query'):
        return False
    return providerAllowed(settings, provider) and name not in settings['disabled_tools']
