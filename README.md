# ddl_scene_finder

씬넘버(시즌/에피소드/씬/샷 ...)를 입력하면 프로젝트 ini 규칙에 따라 해당 씬과 관련된 폴더 경로를 모두 보여주는 툴.

## 실행

```
python main.py                                  # standalone
python main.py --source "Y:/.../scene.hip"      # 시작 시 SOURCE 경로에서 씬넘버 추출
python main.py --config-dir D:/my/projects      # 프로젝트 ini 디렉토리 지정
python dev_reload.py                            # 개발용 (코드 저장 시 창 자동 재생성)
```

## 설치 (빌드본)

[Releases](https://github.com/d-dlzndi/ddl_scene_finder/releases) 에서 `ddl_scene_finder-X.Y.Z.zip` 을 받아 풀고
`ddl_scene_finder.exe` 실행. 파이썬 / PySide 설치는 필요 없습니다.

- 첫 실행 때 exe 옆에 `config` 폴더(settings.ini, dcc.ini, projects/예시)가 만들어집니다.
- **업데이트**: `File > Check for Updates...` → 새 버전이 있으면 **업데이트 설치**.
  내려받은 zip 을 체크섬(SHA-256)으로 검증한 뒤 앱을 종료하고, 지금 폴더의 exe + `_internal` 만 바꾼 다음 다시 실행합니다.
  config 폴더는 그대로 남습니다. 실패하면 원래 버전으로 되돌립니다 (로그: `%TEMP%\ddl_scene_finder_update\update.log`).
  - 실행 중인 폴더에 쓰기 권한이 있어야 합니다 (Program Files 대신 사용자 폴더에 두세요).
  - 앱 창이 여러 개 열려 있으면 파일이 잠겨 실패합니다. 모두 닫고 다시 시도하세요.
  - 직접 업데이트: 새 zip 을 같은 폴더에 덮어 풀어도 됩니다. zip 에는 config 폴더가 없습니다.

## 빌드 / 릴리스 (개발자)

```
uv sync                                   # PyInstaller 포함 개발 환경
uv run python build_exe.py --zip          # dist/ddl_scene_finder/ + zip + zip.sha256
git tag v0.1.0 && git push origin v0.1.0  # GitHub Actions 가 빌드해 Release 에 zip / sha256 첨부
uv run python release_notes.py            # 릴리스 노트 미리보기 (태그 사이 커밋 제목 = 변경 이력)
```

## 사용법

- **SOURCE**: 씬 파일 / 폴더 경로를 입력(또는 끌어다 놓기)하고 Enter 또는 SET → 씬넘버 추출.
  - 폴더 rule(`rule`, `rule_wip` ...): 경로의 앞부분이 일치하면 매칭 (하위 폴더/파일 경로도 가능).
  - 파일명 rule(`rule` 로 시작하고 `name` 으로 끝나는 키, 예: `rule_file_name`): 파일 이름만으로 매칭.
    폴더 구조가 달라도 씬 번호를 추측할 수 있으며, 폴더 결과보다 우선합니다.
- **씬넘버 필드** (SCENE 박스 = SET 으로 적용되는 범위): 수정 후 Enter 또는 SET 으로 적용 (Enter 후 글자 전체 선택). 적용 전에는 SET 버튼이 강조됩니다.
  - 붉은 배경: 마지막 SET 값과 다름 / 회색 글자: 초기값 / 회색 배경 + 점선 테두리: 고정값 (수정 불가)
  - RESET: 마지막으로 SET 한 값으로 되돌림 (바뀐 필드가 있을 때만 활성화)
  - PASTE: 클립보드에 붙여넣을 수 있는 씬넘버(JSON)가 있을 때만 활성화
  - SOURCE 녹색(잠시): 방금 씬넘버 추출에 성공 / 회색: 이미 사용된 경로 / 붉은 테두리: 일치하는 rule 없음
  - 경로 행 녹색: 추출 시 일치한 rule
- **뒤로 / 앞으로** (툴바, Alt+←/→): SET 할 때마다 프로젝트·SOURCE·씬넘버가 이력에 쌓입니다.
- **새로고침 아이콘** (툴바, Alt+Home): 모든 씬넘버를 초기값(ini 기본값, 없으면 0)으로 SET. SOURCE 는 그대로.
- **홈 아이콘** (툴바 / F5): 씬넘버는 그대로 두고 폴더 존재 여부만 다시 확인.
- **SHOW**(파랑): 폴더 열기 / **CREATE**(빨강): 확인 팝업 후 폴더 생성. `default_auto_copy_file_path = yes` 면 생성한 경로를 클립보드에 복사
  (ini 에 값이 없으면 Settings 의 자동 복사 옵션을 따름).
- **OPEN**(노랑): 폴더가 이미 있으면 CREATE 자리에 표시. 그 폴더에서 파일(.ma, .hip ...)을 골라
  연결된 프로그램으로 실행합니다 (탐색기에서 더블클릭한 것과 같음).
- **NOTE** (PROJECT 아래): 프로젝트 메모. 평소엔 잠겨 있고 🔒 를 눌러 풀면 수정할 수 있습니다.
  다시 잠그면(또는 Ctrl+Enter, 프로젝트 전환, 창 닫기) 프로젝트 ini 의 `[SETTING] note` 에 저장됩니다.
  메모칸 아래 손잡이(━)를 끌어 높이 조절, 더블클릭하면 기본 높이(96px)로 돌아갑니다 (높이는 다음 실행에도 유지).
- PROJECT 목록은 `표시 이름  (파일 이름)` 으로 표시됩니다 (`default_title` 이 없으면 파일 이름만).
- 프로젝트 전환 시 이름이 같은 필드 값은 유지됩니다. 단, ini 에 `(값)` / `"값"` 으로 기본값이 명시된 필드는 그 프로젝트의 기본값으로 초기화됩니다.
- Settings > 프로젝트 경로: 비우면 `config\projects` (exe 옆 config 폴더). 상대 경로는 config 폴더 기준.
  `열기` 로 탐색기에서 엽니다.
- Settings > 시작 시 씬넘버: `초기값(0)` / `마지막으로 SET 한 값`.
  마지막 값은 `%APPDATA%/ddl_scene_finder/state.json` 에 저장됩니다.

## 프로젝트 편집

메뉴 > `프로젝트 편집...`, PROJECT 옆 연필 버튼, 또는 Settings > 프로젝트 경로 아래 `프로젝트 편집...`. (별도 창)

- 프로젝트: 새로 만들기 / 복제 / 이름 바꾸기 / 삭제(휴지통으로 이동). 목록은 `표시 이름  (파일 이름)`
- `ini 작성 가이드`: 섹션 / 키 / rule 토큰 작성법([docs/ini_guide.md](docs/ini_guide.md))을 별도 창으로 보여줍니다.
- 설정: 표시 이름, CREATE 후 경로 복사 (전역 설정 따름 / 복사함 / 복사 안 함)
- 씬넘버 필드 [RULE]: 이름, 타입(숫자 / 문자), 기본값(없음 / 기본값 / 고정값), 값. 순서 = 표시 순서
- 경로 섹션: 순서 = 표시 순서(category). `툴에 표시` 를 끄면 ini 에는 남지만 표시하지 않음.
  섹션 키 / 제목 / CREATE 버튼 / rule 목록 편집
- 저장 시 잘못된 이름, 중복, 없는 필드를 참조하는 rule 등을 검사합니다.
- **편집 창으로 저장하면 ini 의 주석은 사라집니다.** 모르는 키 / 섹션은 그대로 보존됩니다.
- 창을 닫으면 프로젝트 목록과 현재 프로젝트를 다시 읽습니다.

## DCC 창 추적 (standalone, Windows)

Houdini / Maya 등 DCC 창을 선택하면, 그 창 제목에 있는 씬 파일 경로를 SOURCE 에 넣고 바로 SET 합니다.
(프로그램 내부 API 없이 창 제목만 읽습니다. DCC 안에서 띄운 경우(launchers)에는 동작하지 않습니다.)

- DCC 창을 선택하는 **시점**에 제목을 한 번 읽고, 경로가 이전과 **달라졌을 때만** 적용합니다.
  DCC 가 아닌 창으로 옮겨가도 마지막 DCC 는 기억하며, 그 창이 닫히면 추적을 멈춥니다.
- 제목에서 먼저 확장자로 끝나는 절대 경로를 찾고, 없으면 파일 이름(예: Fusion 의 `test.comp`)을 찾습니다.
  경로 / 파일 이름에 공백이 있어도 됩니다 (`my scene v2.hip - Houdini` → `my scene v2.hip`).
  파일 이름만 있으면 프로젝트의 파일명 rule 로만 씬넘버를 추측합니다.
- 씬 파일을 못 찾거나 `untitled` 로 시작하면(저장 안 된 씬) 무시합니다. SOURCE 를 직접 고치고 아직 SET 하지 않았으면 덮어쓰지 않습니다.
- SOURCE 옆 🔓/🔒: 잠그면 DCC 를 선택해도 씬넘버를 바꾸지 않습니다. 잠긴 동안 새 씬이 감지되면
  표시가 주황색이 되고, 잠금을 풀면 적용됩니다. 추적 표시(`Houdini · scene.hip`)를 누르면 지금 바로 적용합니다.
- Settings > DCC 창 추적
  - 사용 여부 (기본: 켜짐)
  - 현재 프로젝트 rule 과 맞지 않을 때: 무시하고 알림(기본) / 맞는 다른 프로젝트로 전환 / SOURCE 에만 입력
  - 자동 반복: 마지막 DCC 창이 뒤에 있어도 N 초마다 제목을 다시 읽기 (기본: 꺼짐, 3초)
- 인식할 프로그램 목록: 메뉴 > `DCC 프로그램 목록...` (또는 Settings 의 편집 버튼). `config/dcc.ini` 에 저장되며
  Houdini, Maya, Nuke, Blender, Fusion Studio 가 기본 등록되어 있습니다.
  exe 이름 패턴으로 판별하므로 버전별로 따로 등록할 필요가 없습니다. 저장하면 다음 DCC 선택 때 반영됩니다.
  - 인식 테스트: `맨 앞 창 가져오기` 를 누르고 3초 안에 프로그램 창을 클릭하면 exe 이름 / 제목과 인식 결과를 보여줍니다.
    `이 프로그램 추가` 로 바로 목록에 넣을 수 있습니다.
  - 명령줄로 확인: `python -m core.window_probe` (5초 동안 맨 앞 창을 출력)

## 프로젝트 ini 토큰

자세한 작성법은 [docs/ini_guide.md](docs/ini_guide.md) (프로젝트 편집 창의 `ini 작성 가이드` 버튼과 같은 내용).

| 토큰 | 의미 |
|---|---|
| `{name:000}` | 숫자, 0 개수만큼 자릿수 고정 |
| `{name:a}` | 문자열 |
| `{name?:a}` | optional (값이 비면 생략) |
| `{*}` | 와일드카드 (경로 생성 시 제거) |

## [RULE] 필드 정의

```
shot              = number          ; 기본값 0 (string 은 빈 값)
frame_range_end   = number (101)    ; 수정 가능한 기본값
frame_range_start = number "101"    ; 고정값 (표시만, 수정/복사 불가)
```

`*range_start` / `*range_end` 로 끝나는 필드 쌍은 같은 접두어끼리 묶여 범위(`FRAME [시작] - [끝]`)로 표시됩니다.
