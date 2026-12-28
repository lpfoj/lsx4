import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('platform', choices=('android', 'ios'))
    parser.add_argument('--flutter', required=True, type=Path)
    parser.add_argument('--ui', required=True, type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--build-number', default='1.0')
    parser.add_argument('--edition', choices=('free', 'gold'))
    parser.add_argument('--gradle-home', type=Path)
    parser.add_argument('--temporary-dir', type=Path)
    args = parser.parse_args()
    flutter = args.flutter.resolve()
    sdk = flutter.parent.parent
    version = json.loads((sdk / 'bin/cache/flutter.version.json').read_text(encoding='utf-8'))
    if version.get('frameworkVersion') != '3.47.7' or version.get('dartSdkVersion') != '3.13.5':
        raise SystemExit('Use the reviewed Flutter 3.47.7 / Dart 3.13.5 SDK.')
    ui = args.ui.resolve()
    env = dict(os.environ, CI='true', FLUTTER_SUPPRESS_ANALYTICS='true')
    if args.gradle_home:
        args.gradle_home.mkdir(parents=True, exist_ok=True)
        env['GRADLE_USER_HOME'] = str(args.gradle_home.resolve())
    if args.temporary_dir:
        args.temporary_dir.mkdir(parents=True, exist_ok=True)
        env['TEMP'] = env['TMP'] = str(args.temporary_dir.resolve())
    subprocess.run([str(flutter), '--no-version-check', 'pub', 'get', '--enforce-lockfile'], cwd=ui, env=env, check=True)
    edition = args.edition or ('gold' if args.platform == 'ios' else 'free')
    defines = ['--dart-define=LSX4_PLATFORM=' + args.platform, '--dart-define=LSX4_EDITION=' + edition]
    if args.platform == 'android':
        command = ['build', 'aar', '--no-debug', '--no-profile', '--target-platform', 'android-arm64',
                   '--build-number=' + args.build_number, *defines]
    else:
        if not args.output:
            raise SystemExit('iOS requires an explicit framework output directory.')
        metadata = ui / '.ios/Flutter/AppFrameworkInfo.plist'
        if not metadata.exists():
            template = sdk / 'packages/flutter_tools/templates/module/ios/library/Flutter.tmpl/AppFrameworkInfo.plist'
            metadata.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(template, metadata)
        command = ['build', 'ios-framework', '--release', '--no-debug', '--no-profile', '--no-universal',
                   '--no-codesign', '--output=' + str(args.output.resolve()), *defines]
    subprocess.run([str(flutter), '--no-version-check', *command], cwd=ui, env=env, check=True)


if __name__ == '__main__':
    main()
