# ddl_scene_finder

씬넘버(시즌/에피소드/씬/샷 ...)를 입력하면 프로젝트 ini 규칙에 따라 해당 씬과 관련된 폴더 경로를 모두 보여주는 툴.

## 실행

```
python main.py                                  # standalone
python main.py --source "Y:/.../scene.hip"      # 시작 시 SOURCE 경로에서 씬넘버 추출
python main.py --config-dir D:/my/projects      # 프로젝트 ini 디렉토리 지정
python dev_reload.py                            # 개발용 (코드 저장 시 창 자동 재생성)
```

## 사용법

- **SOURCE**: 씬 파일 / 폴더 경로를 입력(또는 끌어다 놓기)하고 Enter 또는 SET → 씬넘버 추출.
  - 폴더 rule(`rule`, `rule_wip` ...): 경로의 앞부분이 일치하면 매칭 (하위 폴더/파일 경로도 가능).
  - 파일명 rule(`rule` 로 시작하고 `name` 으로 끝나는 키, 예: `rule_file_name`): 파일 이름만으로 매칭.
    폴더 구조가 달라도 씬 번호를 추측할 수 있으며, 폴더 결과보다 우선합니다.
- **씬넘버 필드**: 수정 후 Enter 또는 SET 으로 적용. 적용 전에는 SET 버튼이 강조됩니다.
  - 붉은 배경: 마지막 SET 값과 다름 / 회색: 초기값 또는 고정값
  - RESET: 마지막으로 SET 한 값으로 되돌림 (바뀐 필드가 있을 때만 활성화)
  - PASTE: 클립보드에 붙여넣을 수 있는 씬넘버(JSON)가 있을 때만 활성화
  - SOURCE 회색: 이미 씬넘버 추출에 사용된 경로 / 경로 행 녹색: 추출 시 일치한 rule
- **뒤로 / 앞으로** (툴바, Alt+←/→): SET 할 때마다 프로젝트·SOURCE·씬넘버가 이력에 쌓입니다.
- **새로고침** (툴바 / F5): 씬넘버는 그대로 두고 폴더 존재 여부만 다시 확인.
- **CREATE**: 확인 팝업 후 폴더 생성. `default_auto_copy_file_path = yes` 면 생성한 경로를 클립보드에 복사
  (ini 에 값이 없으면 Settings 의 자동 복사 옵션을 따름).
- 프로젝트 전환 시 이름이 같은 필드 값은 유지됩니다. 단, ini 에 `(값)` / `"값"` 으로 기본값이 명시된 필드는 그 프로젝트의 기본값으로 초기화됩니다.
- Settings > 시작 시 씬넘버: `초기값(0)` / `마지막으로 SET 한 값`.
  마지막 값은 `%APPDATA%/ddl_scene_finder/state.json` 에 저장됩니다.

## 프로젝트 ini 토큰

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
