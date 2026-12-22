# cachy-screen-enhancer

**cachy-screen-enhancer** is a command-line program that corrects the colors and shadows of a display on KDE Plasma. It calculates an *ICC profile*, a file that describes a display to other software, from the properties that the display reports about itself, and has the compositor KWin apply it to everything on the screen. A *colorimeter*, the instrument that display calibration usually needs, is not required.

The corrected display presents itself as a standard color space. [DisplayCAL](https://github.com/eoyilmaz/displaycal-py3) therefore reports that its profile covers 100% of sRGB, Adobe RGB and DCI-P3 with the default choices.

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
  - [Migration from version 1](#migration-from-version-1)
  - [Removal](#removal)
- [Usage](#usage)
  - [Modes](#modes)
  - [Color standards](#color-standards)
  - [Shadows and tone](#shadows-and-tone)
  - [White point](#white-point)
  - [Other display settings](#other-display-settings)
  - [Options](#options)
- [Comparison of modes](#comparison-of-modes)
  - [Differences in shadows](#differences-in-shadows)
  - [Comparing by eye](#comparing-by-eye)
- [Design](#design)
  - [Virtual display](#virtual-display)
  - [DisplayCAL score](#displaycal-score)
  - [Direct scanout](#direct-scanout)
  - [Relation to the original project](#relation-to-the-original-project)
- [Development](#development)
- [Limitations](#limitations)
- [See also](#see-also)
- [License](#license)

## Features

- The correction is calculated for each display from its current state. There are no prebuilt profiles.
- Colors, white point, grays and shadows are corrected together, or without the colors where direct scanout matters more.
- Every choice is made in a menu, and each has a default. The same choices are available as options for use in scripts.
- The previous color settings are saved, and can be restored with one command.
- Administrator rights are not needed, and nothing runs in the background.

## Requirements

- KDE Plasma 6.7 or later in a Wayland session
- The `kscreen-doctor` utility, which is part of libkscreen
- Python 3.11 or later, without further packages

## Installation

The program runs from its own directory:

```sh
git clone https://github.com/galpt/cachy-screen-enhancer
cd cachy-screen-enhancer
./cachy-screen-enhancer
```

The correction stays active after a restart. The program has to be run again only to change a choice, or to correct another display.

### Migration from version 1

Version 1 does not have to be removed first. It is detected automatically, and is removed after the new correction has been applied. This includes:

- its profiles and calibration files in `~/.local/share/icc`;
- the files that it generated in `~/.local/share/cachy-screen-enhancer` and in the `output` directory of the checkout;
- its settings on every other enabled display, which returns to the default of KWin.

The files in an `output` directory are found only in the checkout that version 2 runs from. An existing checkout should therefore be updated with `git pull`, while a separate one can simply be deleted.

Early releases of version 1 also copied profiles to `/usr/share/color/icc/colord`. Only the administrator can delete those, so the program prints the command that does it.

The code of version 1 remains available in the [`v1` branch](https://github.com/galpt/cachy-screen-enhancer/tree/v1), but is no longer maintained. The correction of version 2 should be [removed](#removal) before version 1 is used again.

### Removal

```sh
./cachy-screen-enhancer --remove
```

This deletes the profiles and restores the settings from before the correction. It also removes version 1, if that is still present.

## Usage

Without options, the program asks for a mode, a color standard, a tone curve and a white point. It then shows a summary, and changes nothing until that is confirmed:

```
Summary
  Display                   eDP-1, LEN156FHD
  Mode                      Accuracy
  Color standard            All standards
  Shadows and tone          Gamma 2.2
  White point               D65
  Direct scanout            unavailable
  DisplayCAL profile score  sRGB 100.0%, Adobe RGB 100.0%, DCI-P3 100.0%
  Panel by its EDID         sRGB 58.2%, Adobe RGB 40.1%, DCI-P3 41.3%
```

### Modes

| Mode | Colors | White point and shadows | Direct scanout |
|------|--------|-------------------------|----------------|
| Accuracy | Corrected | Corrected | Unavailable |
| Performance | Unchanged | Corrected | Available |

*Direct scanout* means that a fullscreen window is shown without being composited first, which lowers latency and power consumption. The performance mode is intended for games.

The mode also decides the *Color accuracy* setting of the display in System Settings. The accuracy mode selects *Prefer color accuracy*, with which KWin composites with 16 instead of 10 bits per color. This reduces rounding errors at the cost of some memory bandwidth and power. The performance mode selects *Prefer efficiency*, without which direct scanout is not possible while a profile is active.

### Color standards

The color standard is the color space that the corrected display presents to applications. It is a choice of the accuracy mode, as the performance mode always presents sRGB.

| Standard | sRGB | Adobe RGB | DCI-P3 |
|----------|------|-----------|--------|
| All standards | 100.0% | 100.0% | 100.0% |
| sRGB | 100.0% | 69.3% | 71.2% |
| DCI-P3 | 100.0% | 86.7% | 99.4% |
| Adobe RGB | 100.0% | 100.0% | 85.8% |

The first entry presents the Rec. 2020 color space, which contains the other three. Ordinary sRGB content looks the same with every entry, because KWin converts it to the chosen standard. DCI-P3 is presented with the D65 white of computer displays, in the variant known as *Display P3*.

### Shadows and tone

The *tone curve* determines how bright each level between black and white is, and affects shadows the most.

- **Gamma 2.2** is what most games, films and web pages are made for. Shadows look natural.
- **Gamma 2.4** makes shadows deeper, which suits films in a dark room.
- **sRGB curve** makes shadows lighter, which reveals detail in dark scenes.
- **Deep shadows** makes shadows much darker and leaves the midtones nearly unchanged. The higher contrast lets colors appear more vivid, but the picture is darker than its author intended.

In all cases, black remains black. In the performance mode, every one of the 256 levels of gray also keeps a value of its own, except for the lowest four with deep shadows. In the accuracy mode, this does not hold for the darkest few levels, as explained under [Limitations](#limitations).

### White point

D65 is the daylight white that all of these standards share. Reaching it may lower the brightness slightly, because the strongest channel of the panel has to be reduced. The native white point keeps the full brightness.

### Other display settings

Some settings on the *Display Configuration* page of System Settings affect colors as well.

- **sRGB color intensity** stretches ordinary colors towards the gamut that the profile describes, and would oversaturate them. The program sets it to 0%, and `--remove` restores the previous value.
- **Extended Dynamic Range** (EDR) raises the backlight while HDR content is visible on a laptop, and darkens everything else to compensate. KWin only estimates the brightness of the backlight, so ordinary content may shift slightly during that time. The program does not change this setting, which has no effect on ordinary content otherwise.
- **Adaptive Backlight Modulation** alters colors to save power. KWin turns it off in the accuracy mode. In the performance mode, it should be set to 0.

### Options

| Option | Default | Description |
|--------|---------|-------------|
| `--mode` | `accuracy` | `accuracy` or `performance` |
| `--standard` | `all` | `all`, `srgb`, `dci-p3` or `adobe-rgb` |
| `--tone` | `2.2` | `2.2`, `2.4`, `srgb` or `deep` |
| `--white` | `d65` | `d65` or `native` |
| `--display` | | Name of the display, e.g., `DP-1`. It is needed only if there are several. |
| `--yes` | | Ask nothing, and use the default for every option that is not given |
| `--status` | | Show the state of every display |
| `--remove` | | Restore the previous settings |
| `--version` | | Print the version and exit |

A menu is skipped if its option is given. The following command prepares a display for games without any question:

```sh
./cachy-screen-enhancer --display DP-1 --mode performance --yes
```

## Comparison of modes

Each of the following commands replaces the previous correction and takes effect immediately, so the modes can be tried in any order. An option that is left out returns to its default, and does not keep the value of the previous command.

| Mode | Command | Advantages | Disadvantages |
|------|---------|------------|---------------|
| Default | `./cachy-screen-enhancer --yes` | Most accurate colors and shadows | No direct scanout; the darkest five levels are slightly too dark |
| Deep shadows | `./cachy-screen-enhancer --tone deep --yes` | High contrast, colors can appear more vivid | Inaccurate shadows; the darkest details disappear; no direct scanout |
| Gamma 2.4 | `./cachy-screen-enhancer --tone 2.4 --yes` | Deeper shadows for films in a dark room | Midtones are darker as well; no direct scanout |
| sRGB curve | `./cachy-screen-enhancer --tone srgb --yes` | Detail in dark scenes is easier to see | Less contrast; no direct scanout |
| Performance | `./cachy-screen-enhancer --mode performance --yes` | Direct scanout; accurate shadows down to black | Colors of the panel are not corrected |

The performance mode can be combined with any tone curve, e.g., `--mode performance --tone deep`. If two modes look the same in ordinary use, the default is preferable, because it is the accurate one. The DisplayCAL score does not help with the choice of a tone curve, as it describes only the range of colors.

### Differences in shadows

The following table shows which level of gray appears for a given level in the picture, from 0 (black) to 255 (white). Gamma 2.2 is the default and the accurate result. The values are calculated, and assume that the EDID is right.

| Level in the picture | Gamma 2.2 | Gamma 2.4 | sRGB curve | Deep shadows |
|---------------------:|----------:|----------:|-----------:|-------------:|
| 8 | 8 | 6 | 17 | 2 |
| 16 | 16 | 12 | 23 | 7 |
| 24 | 24 | 19 | 30 | 17 |
| 32 | 32 | 26 | 37 | 26 |
| 64 | 64 | 56 | 66 | 62 |
| 128 | 128 | 120 | 127 | 129 |
| 192 | 192 | 187 | 191 | 193 |

Deep shadows differs from the default mainly below level 40. The difference is obvious in a dark game or film, and hard to see on a bright web page.

### Comparing by eye

A comparison is reliable only if nothing but the mode changes:

1. Set the display to its usual brightness, and turn off Night Light and automatic brightness.
2. Dim the room, as reflections hide the difference between dark grays.
3. Open a picture or a paused video with a dark scene that still contains detail, such as a night landscape.
4. Switch between the modes, and wait a few seconds after each change, so that the eyes can adapt.

The following command switches between the default mode and deep shadows whenever Enter is pressed. It ends with Ctrl+C, and the mode that was named last stays active:

```sh
bash -c 'while true; do for tone in 2.2 deep; do ./cachy-screen-enhancer --tone $tone --yes >/dev/null; read -rp "Now showing: $tone. Press Enter to switch. "; done; done'
```

With several displays, `--display` and the name of one have to be added to every command.

## Design

The program consists of small modules in the `cse` package:

- `color`, `transfer` and `gamut` – calculate with color spaces, tone curves and gamuts;
- `panel` – reads the properties of a panel from its EDID;
- `correction` – derives matrices and curves from a panel and a set of choices;
- `icc` – writes the profile;
- `kwin` – reads and changes the settings of KWin;
- `installer` and `legacy` – install a profile, restore the previous settings and remove version 1;
- `options`, `console` and `cli` – ask for the choices and carry them out;
- `paths` – locates the directories of the user.

### Virtual display

Every display contains a block of data called *Extended Display Identification Data* (EDID), which states its primary colors, white point and gamma. From these, the program calculates a matrix that converts the chosen standard to the panel, and one curve per color channel that corrects the tone and the white point.

Both are stored in the profile in the *MHC2* tag, a format that Microsoft introduced for hardware calibration and that KWin applies as well. The remaining tags of the profile describe the chosen standard rather than the panel. To an application, the panel and its correction together form a *virtual display* with the properties of that standard.

If the EDID is damaged or implausible, the program assumes an sRGB panel, and says so in the summary.

### DisplayCAL score

DisplayCAL compares the gamut that a profile describes with that of each standard. The profile describes the virtual display, so the score depends on the chosen standard and not on the panel. The program calculates the score by the same definition, the shared volume in the CIELAB color space, and stores it where DisplayCAL looks for it.

The score is thus a property of the profile, and not a measurement of the screen. A panel cannot emit colors outside of its own gamut, which the last line of the summary estimates from the EDID. Colors within that gamut are reproduced as the standard demands, as far as the EDID is right, while more saturated ones are limited to what the panel can show. A measurement with a colorimeter includes that physical limit, and gives a lower result on a panel with a small gamut.

The coverage tool that DisplayCAL uses, `viewgam` from ArgyllCMS, is imprecise if two gamuts are nearly identical. A profile that presents sRGB may therefore be given a value between 98% and 100% of sRGB when DisplayCAL calculates the coverage anew.

### Direct scanout

Version 1 disabled direct scanout. KWin skips the color conversion of a window only if every element of the conversion matrix is within 0.00001 of the identity. ICC profiles store numbers in steps of about 0.000015, and ordinary rounding of the sRGB primaries caused an error about ten times larger than the tolerance.

In the performance mode, the program searches the neighborhood of each rounded number for the combination that reproduces sRGB best, which reduces the error to about 0.000002. KWin then treats windows as already converted, and loads the curves into the gamma table of the graphics card, where they cost nothing.

The accuracy mode needs a matrix between two curves. KWin 6.8.4 does not let the graphics card perform this combination by default, so it composites the picture instead.

### Relation to the original project

Version 1 was inspired by [win11hdr-srgb-to-gamma2.2-icm](https://github.com/dylanraga/win11hdr-srgb-to-gamma2.2-icm), which improves shadows on Windows 11. In HDR mode, Windows displays ordinary content with the sRGB curve, although most of it is made for gamma 2.2, and this makes shadows look washed out. The original project replaces one curve with the other, and is correct for that purpose.

KWin already displays ordinary content with gamma 2.2. The error that the original project corrects does not exist there, so applying its curve to KWin, as version 1 did, introduced an error instead. The result was darker shadows than intended, which some users prefer. Version 1 also contained a wrong constant, which merged levels 8 to 16 into nearly the same gray.

Version 2 calculates the curve from what KWin and the panel actually do. Its default, gamma 2.2, is the result that the original project aims for on Windows. The deep shadows choice provides the look of version 1 without its fault.

## Development

The tests require [pytest](https://pytest.org). They simulate KWin, and do not change the settings of the computer:

```sh
python -m pytest
```

One test compares the profile with ArgyllCMS, and is skipped if that is not installed. The others follow colors through a finished profile in the same way as KWin does, and compare the light that a panel would emit with the standard.

Contributions should not add dependencies without need. A report about a display should include the output of `--status`.

## Limitations

- The correction is only as good as the EDID. Some manufacturers store approximate values, and the aging of a panel is not taken into account.
- HDR and wide color gamut have to be turned off for the display, because KWin uses other profiles in those modes.
- In the accuracy mode, KWin approximates the darkest levels, up to about level 6 of 255, with a straight line. They appear slightly darker than intended, and the lowest of them may not be distinguishable from black. The performance mode is not affected.
- With a tone curve other than gamma 2.2, the hue of saturated colors can deviate slightly, because the curve is applied to the channels of the panel.
- Direct scanout has been confirmed with an AMD graphics card on KWin 6.8.4. It also depends on the window and on the graphics driver.

## See also

- [ICC profile](https://en.wikipedia.org/wiki/ICC_profile) and [gamma correction](https://en.wikipedia.org/wiki/Gamma_correction) on Wikipedia
- [Display calibration MHC pipeline](https://learn.microsoft.com/en-us/windows/win32/wcs/display-calibration-mhc) in the Microsoft documentation, which defines the MHC2 tag
- [ArgyllCMS](https://www.argyllcms.com/), the color management system that DisplayCAL is built on

## License

cachy-screen-enhancer is available under the [BSD 3-Clause License](LICENSE).
