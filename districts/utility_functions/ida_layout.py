# coding=utf-8
"""Folders of the component packages in an IDA Districts installation. Since the restructuring a package <Base><Kind>
lies in lib\\Components\\<Base>\\<Kind> (e.g. HydroNmf -> Hydro\\Nmf, DistrictsMo -> Districts\\Mo, GroundCollector and
GroundSurface of the former GroundMo in Districts\\Mo); older installations have the flat folders. The plugin writes
the old names and rewrites them for an installation of the new layout (layoutPaths), so the models it builds show
their icons in both. No Qt."""
import os
import re

# IDA Districts version the plugin builds for, written as :APP (DISTRICTS :VER ...) into every file it generates
DISTRICTS_VERSION = '1.09001'
KINDS = {'nmf': 'Nmf', 'mo': 'Mo', 'for': 'For'}
# folders whose new place does not follow the rule <Base><Kind> -> <Base>/<Kind>
SPECIAL = {'groundmo': 'Districts/Mo', 'psycfuncnmf': 'psycfunc/Nmf'}
#package keys of the Districts helpers below -> old folder name
FOLDERS = {'Mo': 'DistrictsMo', 'Nmf': 'DistrictsNmf', 'Ground': 'GroundMo'}
# sys:Components, its separator (/ or an escaped backslash in a form), an old folder name, the separator again
SYS_PATH = re.compile(r'(sys:Components)(/|\\\\)([A-Za-z]+?(?:nmf|mo|for))(?=/|\\\\)', re.I)


def newLayout(path_districts):
    return os.path.isdir(os.path.join(path_districts or '', 'lib', 'Components', 'Districts', 'Mo'))


def newFolder(old):
    """'HydroNmf' -> 'Hydro/Nmf'; None for a name that is no package folder"""
    if old.lower() in SPECIAL:
        return SPECIAL[old.lower()]
    m = re.match(r'^([A-Za-z]+?)(nmf|mo|for)$', old, re.I)
    if not m:
        return None
    return m.group(1)[0].upper() + m.group(1)[1:] + '/' + KINDS[m.group(2).lower()]


def packageFolder(path_districts, package):
    """folder of 'Mo', 'Nmf' or 'Ground' (the Districts packages) in the installation"""
    old = FOLDERS[package]
    return newFolder(old) if newLayout(path_districts) else old


def componentIcon(path_districts, package, symbol):
    """sys: path of a symbol (.ids) of a Districts component package"""
    return 'sys:Components/{}/symbols/{}'.format(packageFolder(path_districts, package), symbol)


def packageEo(path_districts, package):
    """file of the package's registration (.eo): DistrictsMo.eo holds GroundCollector in the new layout"""
    folder = packageFolder(path_districts, package)
    name = 'DistrictsMo.eo' if folder == 'Districts/Mo' else (folder.replace('/', '') + '.eo')
    return os.path.join(path_districts or '', 'lib', 'Components', *folder.split('/'), name)


def layoutPaths(text, path_districts):
    """sys:Components/<old folder>/ written as the installation's layout (unchanged for the old layout)"""
    if 'sys:Components' not in text or not newLayout(path_districts):
        return text

    def replace(m):
        new = newFolder(m.group(3))
        return m.group(0) if new is None else m.group(1) + m.group(2) + m.group(2).join(new.split('/'))
    return SYS_PATH.sub(replace, text)


def districtsVersion(version=DISTRICTS_VERSION):
    """the number as IDA writes it into a document header: '1.09001' as it is; '1.0.0.0' -> '1.0', '1.1.2.0' -> '1.12'"""
    if version.count('.') == 1:
        # already in the header's form: its trailing zeros are digits of the build number
        return version
    parts = version.split('.')
    return parts[0] + '.' + (''.join(parts[1:4]).rstrip('0') or '0')
