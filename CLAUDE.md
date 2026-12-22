# CLAUDE.md

3D 영상제작용 툴. 씬넘버(시즌/에피소드/씬/샷 …)를 넣으면 프로젝트 ini 규칙에 따라 그 씬의 관련 폴더 경로를 모두 보여준다.
사용자 문서는 [README.md](README.md). 사용자와는 한국어로 대화하고, 코드 주석/docstring 도 한국어로 쓴다.

## 실행 / 개발

- Python 3.12, 패키지 관리는 **uv** (`.venv`). PySide6 + fxgui 11.7.0 (없으면 PySide2 / 순수 Qt 로 fallback).
- `.venv/Scripts/python.exe main.py` (standalone) · `--source <경로>` · `--config-dir <dir>`
- `python dev_reload.py` : 코드 저장 시 창 재생성. **새 모듈을 만들면 `_WATCHED_MODULES` 에 의존성 순서대로 추가.**
- `python -m core.window_probe` : 5초간 맨 앞 창의 exe 이름 / 제목 출력 (DCC 제목 형식 확인용)
- 빌드: `uv run python build_exe.py [--zip] [--version X]` — **반드시 .venv 파이썬** (PyInstaller 는 dev 의존성).
  PATH 의 다른 pyinstaller(시스템 3.11)를 쓰면 다른 환경이 번들되어 PySide 없는 PC 에서 실패했음.
  fxgui 데이터 전체(`--collect-data fxgui`, qss/icons/style.yaml) 포함 후 `prune_fxgui_icons` 가 안 쓰는 아이콘 삭제
  (material 은 기본 `round` 스타일만, fontawesome/simple/beacon 삭제 → 약 2,500 파일). **앱 아이콘은 fxgui material 기본값으로만**
  (`fxgui_bridge.set_theme_icon`; ✎ 같은 기호 글자는 검은 이모지로 그려짐). `.spec` 은 build/ 에 생성. `build/` `dist/` 는 gitignore.
  결과: `dist/ddl_scene_finder/{exe, _internal/}` — **config 는 번들하지 않음** (exe 옆에 첫 실행 때 생성).
  검증 방법: zip 을 임시 폴더에 풀고 PATH=System32 만 둔 환경에서 실행 → 창 제목 / exe 옆 config 생성 확인.
- 버전: `core/version.py` 의 `APP_VERSION` (About / fxgui 상태바에 표시).
- 릴리스: `vX.Y.Z` 태그 push → `.github/workflows/release.yml` (windows-latest, uv sync --frozen,
  build_exe.py --version 태그 --zip) → GitHub Release 에 `ddl_scene_finder-X.Y.Z.zip` + `.zip.sha256` 첨부.
  릴리스 본문은 `release_notes.py` 가 태그 사이 커밋 제목으로 자동 생성 (이번 버전 + 이전 전체, 'vX.Y.Z' 제목 커밋 제외).
  → **커밋 제목이 곧 변경 이력**이므로 사용자에게 의미 있게 쓸 것. 버전 올림 커밋 제목은 `vX.Y.Z`.
  태그 전 `core/version.py` 도 같은 값으로 올려 둘 것 (CI 는 태그 값으로 덮어써서 빌드).
- 자동 업데이트 (사용자 결정: 메뉴에서만 확인 / 별도 설치기 exe / `_internal` 통째 교체 / 실행 중인 폴더에 설치 / 체크섬 검증):
  `File > Check for Updates` → `update_checker` (latest release + assets) → [업데이트 설치] (빌드본만, `install_blocker`)
  → `core/update_installer.prepare_update` (스레드: `.sha256` 또는 GitHub asset digest 로 SHA-256 비교, zip-slip 거부,
  `%TEMP%/ddl_scene_finder_update/<버전>` 에 풂) → **새 버전 안의** 설치기 실행 후 앱 종료.
  설치기 `updater/ddl_updater.py` (표준 라이브러리만, onefile noconsole, `_internal/updater/ddl_scene_finder_updater.exe`):
  pid 종료 대기 → exe / `_internal` 을 `*.update-old` 로 rename (잠김 재시도) → 복사 → 실패 시 롤백 → 재실행.
  교체 대상은 exe + `_internal` 뿐 (config 불변). 설치기 / zip 이름 규칙을 바꾸면 build_exe.py · update_installer · 설치기를 같이 맞출 것.
  v0.1.1 이하는 설치 기능도 설치기도 없음 → 사용자는 이 기능이 든 버전으로 한 번은 수동 업데이트해야 함.
  테스트: 로컬 http.server 로 zip / sha256 을 내놓고 `UpdateCheckResult` 를 직접 만들어 prepare_update / MainWindow 흐름 확인.
- 테마: 기준은 fxgui 저장값 (Window > Theme). Settings 의 테마 콤보는 그 값을 보여 주고 `FXMainWindow.set_theme` 로 적용.
  settings.ini 의 theme 은 기록용.
- 아이콘: `img/icon.ico` (없으면 icon.png) → `core.app_settings.APP_ICON_PATH`. 빌드는 exe `--icon` + img/ 를 `_internal` 에 번들.
  ini 작성 가이드 `docs/ini_guide.md` 도 번들 (`INI_GUIDE_PATH`). ini 문법을 바꾸면 가이드도 같이 고칠 것.
- build_exe.py 는 stdout 을 UTF-8 로 바꿔 출력 (Actions 러너 콘솔이 cp1252 라 한국어 print 에서 죽었음).
- 경로 기준: `core/app_settings.py` 의 `APP_DIR` (개발 = 저장소 루트, 빌드 = exe 폴더) / `CONFIG_ROOT = APP_DIR/config`.
  `config_dir` 설정은 비우면 `config/projects`, 상대 경로는 config 기준.
  `config_example/` 은 배포용 예시 — `ensure_config_root()` 가 **없는 항목만** 복사 (기존 config 절대 덮어쓰지 않음).
- 테스트 스위트 없음. 검증은 임시 스크립트로 한다:
  - GUI 는 `QT_QPA_PLATFORM=offscreen` 으로 위젯을 직접 조작 (offscreen 은 폰트가 없으니 **스크린샷은 실제 플랫폼으로** `widget.grab()`).
  - `AppState` 는 `%APPDATA%` 의 실제 state.json 을 쓰므로 테스트에선 경로를 임시 파일로 바꿀 것.
  - CREATE 는 `QMessageBox.question` 확인창을 띄우므로 테스트에선 패치해야 멈추지 않는다.
  - 콘솔이 cp949 라 한국어 / 특수문자 출력 시 `PYTHONIOENCODING=utf-8`.
  - lint: `uvx pyflakes core ui main.py` (fxgui_bridge 의 Qt re-export, dev_reload 의 import 경고는 의도된 것)

## 구조

```
core/   Qt 의존성 없는 순수 파이썬
  ini_parser.py      프로젝트 ini → ProjectConfig (FieldSpec, RangeSpec, PathEntry). 매번 새 ConfigParser
  path_resolver.py   값 + rule → 경로 (정방향)
  path_extractor.py  경로 → 값 (역방향, extract_values → Extraction)
  app_settings.py    AppSettings (config/settings.ini: [GENERAL], [DCC]) / AppState (%APPDATA%/ddl_scene_finder/state.json)
  history.py         SET 이력 (뒤로/앞으로)
  project_note.py    프로젝트 메모 [SETTING] note 읽기/쓰기 (한 줄 이스케이프 \n \; \\, note 줄만 텍스트 치환 → 주석 보존)
  project_document.py 프로젝트 ini ↔ 편집용 모델 ProjectDocument (모르는 키 / 섹션 보존, 주석은 사라짐)
  dcc_registry.py    config/dcc.ini ↔ DccProgram (exe 패턴, 확장자, 제목 정규식)
  update_checker.py  GitHub latest release 로 새 버전 확인 + 배포 zip / .sha256 asset (urllib)
  update_installer.py 자동 업데이트 앱 쪽: 다운로드 / 체크섬 / 압축 해제 / 설치기 실행
  window_probe.py    ctypes user32: 창 제목 / exe 이름, SetWinEventHook 포커스 감시 (Windows 전용)
ui/
  main_window.py     MainWindow(FXMainWindow). 전체 연결
  project_note_widget.py PROJECT 아래 NOTE (🔒 잠김 = 읽기 전용, 잠글 때 / 프로젝트 전환 / 닫기 때 저장,
                     아래 손잡이로 높이 조절 → state.json note_height)
  scene_number_bar.py SOURCE 입력 + 프로젝트 선택 슬롯 + 씬넘버 필드 + SET/RESET/COPY/PASTE
  path_group_widget.py PATH 섹션별 행 (SHOW / CREATE 또는 OPEN / COPY)
  path_checker.py    폴더 존재 확인 백그라운드 스레드 (UI 버벅임 방지)
  dcc_tracker.py     DccTracker(포커스 시점 제목 읽기) + DccTrackWidget(락 / 추적 표시)
  dcc_registry_dialog.py  DCC 프로그램 목록 편집 창 (Settings 와 별도 창)
  project_editor_dialog.py 프로젝트 목록 / ini 폼 편집 창 (별도 창, 메뉴 + PROJECT 옆 ✎)
  settings_dialog.py
third_party/fxgui_bridge.py  Qt / fxgui 브리지. ui 코드는 Qt 모듈을 항상 여기서 import.
                             TOOL_STYLESHEET(중앙 위젯), SOURCE_STRIP_STYLESHEET(SOURCE 띠)
updater/ddl_updater.py   자동 업데이트 설치기 (별도 exe, 앱 코드 import 안 함)
launchers/, core/mel_caller.py, core/houdini_utils.py   Maya / Houdini 내부 실행용
```

데이터 흐름: SOURCE 경로 →(source_submitted) extract_values → `set_values(apply=True)` →(values_applied) 경로 그룹 갱신 + 존재 확인 + state 저장 + 이력 push.
DCC 창 포커스 →(DccTracker.scene_detected) 락이 아니면 SOURCE 에 넣고 SET.

## 사용자가 정한 규칙 (바꾸지 말 것)

- **DCC 내부 실행 코드(launchers/, mel_caller, houdini_utils)는 건드리지 않는다.** 개발은 standalone 위주.
  DCC 창 추적은 `MainWindow(track_dcc_windows=True)` 를 넘기는 main.py 에서만 켜진다.
- rule 키: `startswith("rule")` = 경로 rule. 그중 `endswith("name")` = **파일명 rule** (파일 이름만 전체 매칭,
  폴더 구조가 이상해도 씬 추측용, 폴더 결과보다 우선). 나머지는 폴더 rule (경로 앞부분 매칭).
- [RULE] 필드: `number`, `number (101)` = 수정 가능한 기본값, `number "101"` = 고정값(표시만, 수정/복사 불가).
  `*range_start` / `*range_end` 쌍은 범위로 묶어 표시.
- SET 은 명시적: 필드 값은 Enter / SET 으로만 확정. Enter 로 확정하면 그 필드 글자 전체 선택. SOURCE 가 마지막 사용 경로와 다르면 SET = SOURCE 파싱.
- PASTE 는 COPY 한 JSON 붙여넣기 용도로만 쓴다 (다른 용도로 바꾸지 말 것).
- 프로젝트 전환: 같은 이름 필드 값은 유지, ini 에 기본값이 명시된 필드만 그 프로젝트 기본값으로 초기화.
- auto_copy = CREATE 로 폴더를 만들었을 때 그 경로 복사. 프로젝트 ini 값이 전역 설정보다 우선.
- 시작 시 씬넘버: 설정에서 초기값(0) / 마지막 값 선택.
- 프로젝트 메모: ini [SETTING] note. 평소 잠김, 잠금 해제해야 수정.
- fxgui File 메뉴의 Hide / Hide Others (macOS 식 앱 숨기기)는 제거함.
- 툴바: **홈 아이콘 = 폴더 존재만 재확인 (F5), 새로고침 아이콘 = 씬넘버 초기값으로 SET (Alt+Home, SOURCE 는 그대로)** — 사용자가 일부러 바꿈. 뒤로/앞으로 = SET 이력.
- DCC 추적:
  - DCC 창이 **포커스되는 시점의 제목만** 읽는다 (뒤에 있는 창은 확인 안 함). 주기적 재확인은 옵션(기본 꺼짐, 초 단위).
  - 비 DCC 창으로 가도 마지막 DCC 기억, 그 창이 닫히면 추적 중지.
  - 감지 경로가 **이전과 다를 때만** 적용. 락은 수동으로만. 시작 시 켜짐(설정에서 끌 수 있음).
  - 제목에서 절대 경로 → 없으면 확장자 붙은 파일 이름(Fusion 은 `test.comp` 만 표시) → `untitled*` / 없음은 무시.
  - 현재 프로젝트와 안 맞으면: ignore(기본) / switch(맞는 프로젝트로 전환) / fill(SOURCE 에만).
  - 사용자가 SOURCE 를 고치고 SET 안 했으면 자동으로 덮어쓰지 않음.
- 상태 색: 필드 붉은 배경 = 마지막 SET 과 다름, 회색 = 기본값/고정값, 경로 행 녹색 = 추출 시 일치한 rule,
  SOURCE 녹색(잠시) = 추출 성공 → 회색 = 사용된 경로, 붉은 테두리 = 일치 rule 없음. SET 주황 = 미확정 변경.
  배경색은 반투명 rgba (dark / light 테마 모두 읽히게). SOURCE 띠는 테마와 무관하게 항상 어두운 색.
  흐린 글자(기본값 필드, 없는 폴더)는 너무 어둡지 않게 테마 밝기별 색 (`fxgui_bridge.tool_stylesheet()`).
  고정값 필드 = 회색 반투명 배경 + 점선 테두리. SHOW 파랑 / CREATE 빨강 / OPEN 노랑 (폴더가 있으면 CREATE 자리에, 파일 골라 연결 프로그램으로 실행). 씬넘버~frame 필드는 "SCENE" 박스 (SET 범위 표시, PROJECT 는 박스 밖).

## 작업 방식 (사용자 선호)

- 코딩 전에 모호한 부분 / 결정이 필요한 부분을 먼저 정리해서 묻는다 (큰 기능일 때). 답을 받으면 바로 구현.
- 노련한 파이썬 개발자 수준의 가독성: 명확한 이름, 타입 힌트, 작은 함수, 모듈 docstring 에 동작 설명.
- 작업 단위마다 **커밋한다** (메시지는 영어 요약 + 본문). 사용자가 직접 고친 미커밋 파일
  (`config/settings.ini`, 레이아웃 미세 조정 등)은 섞지 말고 그대로 둔다 — 사용자가 따로 커밋함.
- 사용자가 UI 레이아웃을 직접 손보기도 한다 (scene_number_bar 의 그리드 / 버튼 배치 등). 수정 전 `git diff` 로 확인하고 보존할 것.
- UI 변경 후에는 실제 플랫폼 스크린샷으로 dark / light 둘 다 확인.

## 알려진 문제 / 남은 일

- fxgui light 테마는 QListWidget 항목 체크 표시를 그리지 않음 → 목록 항목 체크박스 대신 별도 QCheckBox 사용.
- 스크린샷에서 경로 그룹이 겹쳐 그려지는 건 테스트 artefact: 프로젝트 전환 직후 deleteLater 된 이전 그룹이 남아 있음.
  grab 전에 `QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)` + processEvents.
- 빌드 파일 수: 아이콘 정리 후 ~2,500 (그중 material round ~2,190). 실제 쓰는 아이콘만 남기는 건 미정.
- DCC 제목 정규식은 실제 Maya / Nuke / Blender / Fusion 창으로 검증되지 않음 (가짜 창으로만 테스트).
  사용자가 실제 제목을 주면 dcc.ini / 목록 창 인식 테스트로 맞출 것.
- 이름만 있는 제목의 파일 이름은 제목 맨 앞 / `[ ( " *` 뒤 / ` - ` 뒤 / `: ` 뒤에서 시작해야 인식 (공백은 허용).
  이름 안의 괄호와 ` - ` 는 지원 안 함.
- 빌드본 state.json 은 개발본과 같은 `%APPDATA%/ddl_scene_finder/state.json` 을 공유함.
- GitHub Actions release workflow 는 v0.1.0 태그에서 처음 실행 — 실패 시 Actions 로그 확인.
