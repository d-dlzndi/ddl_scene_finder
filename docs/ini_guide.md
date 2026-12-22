# 프로젝트 ini 작성 가이드

프로젝트 하나 = ini 파일 하나 (`config/projects/*.ini`). 파일 이름이 프로젝트 이름이 됩니다.
'프로젝트 편집' 창으로 대부분 고칠 수 있고, 직접 고쳐도 됩니다.

> 편집 창으로 저장하면 ini 의 **주석(`;` 줄)은 사라집니다.** 모르는 키 / 섹션은 그대로 남습니다.
> 파일은 **UTF-8** 로 저장하세요.

---

## 전체 예시

```ini
[SETTING]
default_title = 프로젝트 TV판
default_auto_copy_file_path = yes
category = PATH_WORK, PATH_RENDER

[RULE]
season = number
episode = number
scene = number
shot = number
shotname = string
frame_range_start = number "101"
frame_range_end = number (101)

[PATH_WORK]
title = 작업
rule = Y:\01_scenes\season{season:00}\ep{season:0}{episode:00}\sc{scene:000}\{shot:0000}{shotname?:a}\
rule_wip = Y:\01_scenes\season{season:00}\ep{season:0}{episode:00}\wip\{shot:0000}{shotname?:a}\
rule_file_name = pr{season:0}_{season:0}{episode:00}_{scene:000}_{shot:0000}{shotname?:a}{*}
create_folder_button = no

[PATH_RENDER]
title = 렌더
rule = Z:\season{season:00}\ep{season:0}{episode:00}\sc{scene:000}\{shot:0000}\03_FX\
create_folder_button = yes
```

---

## [SETTING] 프로젝트 설정

| 키 | 값 | 설명 |
|---|---|---|
| `default_title` | 문자열 | 툴에 표시할 프로젝트 이름. 목록에는 `표시 이름  (파일 이름)` 으로 보입니다. 생략하면 파일 이름. |
| `default_auto_copy_file_path` | `yes` / `no` | CREATE 로 폴더를 만들면 그 경로를 클립보드에 복사. 생략하면 Settings 의 전역 설정을 따름. |
| `note` | 문자열 | 프로젝트 메모 (메인 창 NOTE). 한 줄로 저장: `\n` = 줄바꿈, `\;` = `;`, `\\` = `\`. 메인 창에서 쓰는 것을 권장. |
| `category` | 섹션 이름, 쉼표 구분 | 화면에 보여줄 `[PATH_*]` 섹션과 그 **순서**. 여기 없는 섹션은 ini 에 있어도 표시되지 않습니다. |

---

## [RULE] 씬넘버 필드

`이름 = 타입 [기본값]` 형식. 적은 순서대로 씬넘버 칸이 표시됩니다.
이름은 영문자와 `_` 만 사용하세요 (rule 의 `{이름:...}` 과 같아야 합니다).

| 작성 | 의미 |
|---|---|
| `shot = number` | 숫자. 기본값 0 |
| `shotname = string` | 문자. 기본값 빈 값 |
| `frame_range_end = number (101)` | **수정 가능한 기본값** 101 (회색으로 표시) |
| `frame_range_start = number "101"` | **고정값** 101. 표시만 하고 수정 / 복사하지 않음 |

- `xxx_range_start` / `xxx_range_end` 쌍은 한 줄에 범위(`FRAME [시작] - [끝]`)로 묶여 표시됩니다.
- 프로젝트를 바꾸면 이름이 같은 필드 값은 이어받습니다. 단 `(값)` / `"값"` 으로 기본값을 적은 필드는
  그 프로젝트의 기본값으로 초기화됩니다.

---

## [PATH_*] 경로 섹션

섹션 이름은 자유 (영문자 / 숫자 / `_` / `-`). 보통 `PATH_` 로 시작합니다.
`[SETTING] category` 에 넣어야 화면에 나옵니다.

| 키 | 설명 |
|---|---|
| `title` | 화면에 보일 그룹 제목. 생략하면 섹션 이름 |
| `rule`, `rule_wip`, `rule_xxx` ... | `rule` 로 시작하는 키 = **폴더 rule**. 한 섹션에 여러 개 가능 (행 하나씩) |
| `rule_file_name`, `rule_xxx_name` | `rule` 로 시작하고 `name` 으로 끝나는 키 = **파일 이름 rule** |
| `create_folder_button` | `yes` 면 없는 폴더에 CREATE 버튼 표시 (기본 `no`) |

### 폴더 rule

- 씬넘버 → 폴더 경로를 만들고, SHOW / CREATE / COPY 버튼을 보여줍니다.
- SOURCE 에서 씬넘버를 읽을 때는 경로의 **앞부분**이 rule 과 맞으면 됩니다.
  (rule 폴더 아래의 하위 폴더나 씬 파일 경로를 넣어도 인식)
- `\` 와 `/` 는 구분하지 않고, 대소문자도 구분하지 않습니다.
- 폴더 / 파일 이름의 **공백도 그대로** 적으면 됩니다. 예: `D:\My Project\ep{episode:00}\`

### 파일 이름 rule

- 경로가 아니라 **파일 이름만** 비교합니다 (확장자는 있어도 없어도 됨). 이름 **전체**가 맞아야 합니다.
- 폴더 구조가 규칙과 달라도 파일 이름으로 씬넘버를 추측할 수 있고, 폴더 rule 결과보다 **우선**합니다.
- 보통 버전 / 작업자 등 뒷부분은 `{*}` 로 받습니다: `ep{episode:00}_sc{scene:000}_{shot:0000}{*}`
  → `ep05_sc010_0020_v003_kim.hip` 인식

---

## rule 토큰

| 토큰 | 경로 만들기 | 경로 읽기 |
|---|---|---|
| `{name:000}` | 숫자를 0 개수만큼 자릿수 맞춤 (`{shot:0000}` → `0020`) | 정확히 그 자릿수의 숫자 |
| `{name:0}` | 자릿수 맞춤 없음 (`{season:0}` → `1`) | 숫자 1자리 |
| `{name:a}` | 문자열 그대로 | 영문자 / 숫자 1자 이상 (공백, `_`, `-` 는 포함하지 않음) |
| `{name?:a}`, `{name?:000}` | 값이 비면 토큰 전체 생략 | 없어도 매칭 |
| `{*}` | 제거됨 | 아무 글자나 (폴더 rule 은 한 폴더 이름 안에서만) |

- 같은 필드를 여러 번 써도 됩니다: `season{season:00}\ep{season:0}{episode:00}` 는 두 위치의 season 이
  같을 때만 인식합니다.
- 숫자 토큰이 붙어 있으면(`{season:0}{episode:00}`) 자릿수로 경계를 나누므로 자릿수를 정확히 적으세요.

---

## 자주 하는 실수

- `category` 에 섹션을 안 넣음 → 화면에 안 보임
- rule 에 `[RULE]` 에 없는 필드 이름을 씀 → 편집 창 저장 시 경고
- 파일 이름 rule 의 키가 `name` 으로 끝나지 않음 (`rule_file`) → 폴더 rule 로 취급됨
- ini 를 UTF-8 이 아닌 인코딩(ANSI / cp949)으로 저장 → 한국어 제목이 깨지거나 읽기 실패
