#!/usr/bin/env python3
"""Validate deps/dependencies.json against the tree, or print vendored versions.

Usage:
  check-metadata.py           validate the manifest
  check-metadata.py versions  print the current version of every entry
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MANIFEST = os.path.join(ROOT, 'deps', 'dependencies.json')
UPDATER_DIR = os.path.join(ROOT, 'tools', 'dep_updaters')
# Scripts in tools/dep_updaters that are helpers of another updater.
HELPER_SCRIPTS = {'update-c-ares.mjs', 'utils.sh'}
# Externalization options that are not --shared-* flags in configure.py.
NON_SHARED_OPTIONS = {'--with-intl=system-icu'}


def read(path):
  with open(os.path.join(ROOT, path), encoding='utf-8') as f:
    return f.read()


def macro_value(text, macro):
  m = re.search(r'^\s*#\s*define\s+' + re.escape(macro) + r'\s+("?)([^"\s/]+)\1', text, re.M)
  if not m:
    raise ValueError(f'macro {macro} not found')
  return m.group(2)


def vendored_version(spec):
  if spec is None:
    return None
  kind = spec['type']
  text = read(spec['file'])
  if kind == 'package.json':
    return json.loads(text)['version']
  if kind == 'define':
    return macro_value(text, spec['macro'])
  if kind == 'defines':
    return '.'.join(macro_value(text, m) for m in spec['macros'])
  if kind == 'file':
    return text.strip()
  if kind == 'regex':
    m = re.search(spec['regex'], text)
    if not m:
      raise ValueError(f'regex {spec["regex"]!r} did not match')
    return m.group(1)
  raise ValueError(f'unknown version type {kind}')


def shared_flags_in_configure():
  text = read('configure.py')
  flags = set(re.findall(r"add_argument\('(--shared-[A-Za-z0-9_-]+)'", text))
  # The builtin flags are generated from shareable_builtins, so the literal
  # prefix in that add_argument call is not a flag by itself.
  flags = {f for f in flags if not f.endswith(('-includes', '-libname', '-libpath', '-'))}
  builtins = text[text.index('shareable_builtins = {'):]
  builtins = builtins[:builtins.index('}')]
  for builtin in re.findall(r"'([^']+)': 'deps/", builtins):
    flags.add(f'--shared-builtin-{builtin}-path')
  return flags


def workflow_job_ids(path):
  return set(re.findall(r'^\s*- id: (\S+)', read(path), re.M))


def gitignored(path):
  r = subprocess.run(['git', 'check-ignore', '-q', path], cwd=ROOT)
  return r.returncode == 0


def validate(manifest):
  errors = []
  deps = manifest['dependencies']
  covered_dirs = set()
  used_scripts = set()
  for name, dep in deps.items():
    for key in ('path', 'kind', 'description', 'upstream', 'version', 'update', 'build'):
      if key not in dep:
        errors.append(f'{name}: missing field {key}')
    path = dep.get('path', '')
    if not os.path.exists(os.path.join(ROOT, path)):
      errors.append(f'{name}: path {path} does not exist')
    if path.startswith('deps/'):
      covered_dirs.add(path.split('/')[1])
    try:
      vendored_version(dep.get('version'))
    except (OSError, ValueError, KeyError) as e:
      errors.append(f'{name}: cannot read version: {e}')
    update = dep.get('update', {})
    script = update.get('script')
    if script and script.startswith('tools/dep_updaters/'):
      used_scripts.add(os.path.basename(script))
      if not os.path.exists(os.path.join(ROOT, script)):
        errors.append(f'{name}: update script {script} does not exist')
    workflow = update.get('workflow')
    if workflow and not os.path.exists(os.path.join(ROOT, workflow)):
      errors.append(f'{name}: workflow {workflow} does not exist')
    elif workflow and update.get('job') and update['job'] not in workflow_job_ids(workflow):
      errors.append(f'{name}: job id {update["job"]} not found in {workflow}')

  for entry in sorted(os.listdir(os.path.join(ROOT, 'deps'))):
    full = os.path.join('deps', entry)
    if (os.path.isdir(os.path.join(ROOT, full)) and entry not in covered_dirs and
        not gitignored(full)):
      errors.append(f'deps/{entry} has no entry in the manifest')

  for script in sorted(os.listdir(UPDATER_DIR)):
    if (script.startswith('update-') and script not in used_scripts and
        script not in HELPER_SCRIPTS):
      errors.append(f'tools/dep_updaters/{script} is not referenced by any entry')

  manifest_flags = {d['build'].get('shared') for d in deps.values() if d.get('build', {}).get('shared')}
  manifest_flags -= NON_SHARED_OPTIONS
  configure_flags = shared_flags_in_configure()
  for flag in sorted(configure_flags - manifest_flags):
    errors.append(f'configure option {flag} is not listed under any entry')
  for flag in sorted(manifest_flags - configure_flags):
    errors.append(f'manifest lists {flag}, which configure.py does not define')

  gyp_variables = {d['build'].get('gyp_variable') for d in deps.values() if d.get('build', {}).get('gyp_variable')}
  sbom_flags = set(re.findall(r"'shared_flag': '(node_shared_\w+)'", read('tools/sbom/generate_sbom.py')))
  for flag in sorted(sbom_flags - gyp_variables):
    errors.append(f'tools/sbom/generate_sbom.py uses {flag}, which no entry lists as gyp_variable')
  return errors


def main(argv):
  with open(MANIFEST, encoding='utf-8') as f:
    manifest = json.load(f)
  if argv[1:] == ['versions']:
    width = max(len(n) for n in manifest['dependencies'])
    for name, dep in manifest['dependencies'].items():
      try:
        version = vendored_version(dep['version'])
      except (OSError, ValueError, KeyError) as e:
        version = f'error: {e}'
      print(f'{name:{width}}  {version if version is not None else "-"}')
    return 0
  if argv[1:]:
    print(__doc__, file=sys.stderr)
    return 2
  errors = validate(manifest)
  for e in errors:
    print(f'error: {e}', file=sys.stderr)
  print(f'{os.path.relpath(MANIFEST, ROOT)}: {len(manifest["dependencies"])} entries, {len(errors)} problems')
  return 1 if errors else 0


if __name__ == '__main__':
  sys.exit(main(sys.argv))
