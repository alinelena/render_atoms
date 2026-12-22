import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ApplicationWindow {
    id: win
    readonly property var t: ctrl.uiThemeColors
    property bool quitting: false

    width: 1140
    height: 780
    minimumWidth: 760
    minimumHeight: 540
    visible: true
    title: "render_atoms — Blender Structure Renderer"
    color: win.t.windowBg

    palette.window: win.t.windowBg
    palette.windowText: win.t.textPrimary
    palette.base: win.t.inputBg
    palette.alternateBase: win.t.subtleBg
    palette.text: win.t.textPrimary
    palette.button: win.t.subtleBg
    palette.buttonText: win.t.textPrimary
    palette.highlight: win.t.accent
    palette.highlightedText: win.t.onAccent
    palette.placeholderText: win.t.placeholderText
    palette.mid: win.t.border
    palette.dark: win.t.divider

    onClosing: function(close) {
        win.quitting = true
        close.accepted = true
        structureWin.visible = false
        styleWin.visible = false
        cameraWin.visible = false
        lightsWin.visible = false
        selectionsWin.visible = false
        recipeWin.visible = false
        editWin.visible = false
        logWin.visible = false
        ctrl.requestQuit()
    }

    function toggleToolWindow(w) {
        if (w.visible) {
            w.cancelAndClose()
        } else {
            w.openPanel()
        }
    }

    function toggleLogWindow() {
        if (logWin.visible) {
            logWin.visible = false
        } else {
            logWin.show()
            logWin.raise()
            logWin.requestActivate()
        }
    }

    function resolveSwatchColor(name) {
        var s = (name || "").trim().toLowerCase()
        if (s === "studio" || s === "dark") return "#1e293b"
        if (s === "transparent") return "#e2e8f0"
        if (s === "white") return "#ffffff"
        if (s === "black") return "#000000"
        if (s.indexOf(",") >= 0) {
            var parts = s.split(",")
            if (parts.length === 3) {
                var r = parseInt(parts[0])
                var g = parseInt(parts[1])
                var b = parseInt(parts[2])
                if (!isNaN(r) && !isNaN(g) && !isNaN(b))
                    return Qt.rgba(r / 255.0, g / 255.0, b / 255.0, 1.0)
            }
        }
        return s !== "" ? s : "#ffffff"
    }

    // Inline reusable label for form rows
    component FormLabel: Label {
        font.pixelSize: 12
        font.weight: Font.Medium
        color: win.t.textSecondary
        Layout.alignment: Qt.AlignVCenter
        Layout.preferredWidth: 102
    }

    component SectionHeading: Label {
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 0.6
        color: win.t.textMuted
        Layout.topMargin: 8
        Layout.bottomMargin: 2
    }

    component ToolMenuButton: Rectangle {
        id: tmb
        property string text: ""
        property bool active: false
        signal clicked()

        implicitHeight: 28
        implicitWidth: tmbLbl.implicitWidth + 14
        radius: 6
        color: tmb.active
               ? (tmbMa.pressed ? win.t.accentPressed : (tmbMa.containsMouse ? win.t.accentHover : win.t.accent))
               : (tmbMa.pressed ? win.t.pressedBg : (tmbMa.containsMouse ? win.t.hoverBg : win.t.subtleBg))
        border.color: tmb.active ? win.t.accentPressed : win.t.border
        border.width: win.t.borderWidth

        Label {
            id: tmbLbl
            anchors.centerIn: parent
            text: tmb.text
            font.pixelSize: 11
            font.weight: Font.Medium
            color: tmb.active ? win.t.onAccent : win.t.textPrimary
        }

        MouseArea {
            id: tmbMa
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: tmb.clicked()
        }
    }

    component PopupFooter: Rectangle {
        id: pf
        property string errorText: ""
        signal cancelClicked()
        signal applyClicked()
        signal okClicked()

        Layout.fillWidth: true
        color: win.t.windowBg
        implicitHeight: pfCol.implicitHeight

        Rectangle {
            anchors.top: parent.top
            width: parent.width
            height: win.t.borderWidth
            color: win.t.divider
        }

        ColumnLayout {
            id: pfCol
            width: parent.width
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.leftMargin: 12
                Layout.rightMargin: 12
                Layout.topMargin: 8
                visible: pf.errorText !== ""
                color: win.t.dangerSoftBg
                border.color: win.t.dangerSoftBorder
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: pfErrLbl.implicitHeight + 10

                Label {
                    id: pfErrLbl
                    anchors.fill: parent
                    anchors.margins: 5
                    text: pf.errorText
                    color: win.t.dangerSoftText
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: 10
                spacing: 8

                Item { Layout.fillWidth: true }

                Button {
                    text: "Cancel"
                    implicitWidth: 78
                    implicitHeight: 30
                    focusPolicy: Qt.StrongFocus
                    onClicked: {
                        forceActiveFocus()
                        pf.cancelClicked()
                    }
                }
                Button {
                    text: "Apply"
                    implicitWidth: 78
                    implicitHeight: 30
                    focusPolicy: Qt.StrongFocus
                    onClicked: {
                        forceActiveFocus()
                        pf.applyClicked()
                    }
                }
                Button {
                    id: pfOkBtn
                    text: "OK"
                    implicitWidth: 78
                    implicitHeight: 30
                    focusPolicy: Qt.StrongFocus
                    contentItem: Text {
                        text: pfOkBtn.text
                        color: win.t.onAccent
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 6
                        color: pfOkBtn.down ? win.t.accentPressed : (pfOkBtn.hovered ? win.t.accentHover : win.t.accent)
                        border.color: win.t.accentPressed
                        border.width: win.t.borderWidth > 1 ? 2 : 0
                    }
                    onClicked: {
                        forceActiveFocus()
                        pf.okClicked()
                    }
                }
            }
        }
    }

    FileDialog {
        id: inputDialog
        title: "Select Structure File"
        nameFilters: ["Structure files (*.cif *.extxyz *.xyz)", "All files (*)"]
        onAccepted: structureWin.dInputFile = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: outputDialog
        title: "Choose Output Path"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Images / Video (*.png *.svg *.mp4 *.gif *.webm)", "All files (*)"]
        onAccepted: structureWin.dOutputFile = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: svgDialog
        title: "Choose SVG Output Path"
        fileMode: FileDialog.SaveFile
        nameFilters: ["SVG files (*.svg)", "All files (*)"]
        onAccepted: structureWin.dSvgOut = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: loadCfgDialog
        title: "Load Configuration File"
        nameFilters: ["Config files (*.yaml *.yml *.toml *.json)", "All files (*)"]
        onAccepted: ctrl.loadConfig(selectedFile.toString())
    }

    FileDialog {
        id: saveCfgDialog
        title: "Save Configuration File"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "yaml"
        nameFilters: ["YAML config (*.yaml *.yml)", "JSON config (*.json)", "All files (*)"]
        onAccepted: ctrl.saveConfig(selectedFile.toString())
    }

    // ============================================================
    // FLOATING TOOL WINDOWS (staged drafts with Cancel / Apply / OK)
    // ============================================================

    Window {
        id: structureWin
        objectName: "structureWin"
        transientParent: win
        title: "Structure — render_atoms"
        width: 450
        height: 580
        minimumWidth: 380
        minimumHeight: 420
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dInputFile: ""
        property string dOutputFile: ""
        property string dSvgOut: ""
        property bool dSvgOnly: false
        property bool dSaveBlend: true
        property string dBlendOut: ""
        property bool dUnitCell: true
        property string dBoundary: "vesta"
        property double dBondScale: 1.2
        property int dRepeatX: 1
        property int dRepeatY: 1
        property int dRepeatZ: 1
        property string dFrameSpec: ""
        property double dFps: 24.0
        property bool dSaveFrames: false

        function currentDraftMap() {
            return {
                inputFile: dInputFile,
                outputFile: dOutputFile,
                svgOut: dSvgOut,
                svgOnly: dSvgOnly,
                saveBlend: dSaveBlend,
                blendOut: dBlendOut,
                unitCell: dUnitCell,
                boundary: dBoundary,
                bondScale: dBondScale,
                repeatX: dRepeatX,
                repeatY: dRepeatY,
                repeatZ: dRepeatZ,
                frameSpec: dFrameSpec,
                fps: dFps,
                saveFrames: dSaveFrames
            }
        }

        function openPanel() {
            dInputFile = ctrl.inputFile
            dOutputFile = ctrl.outputFile
            dSvgOut = ctrl.svgOut
            dSvgOnly = ctrl.svgOnly
            dSaveBlend = ctrl.saveBlend
            dBlendOut = ctrl.blendOut
            dUnitCell = ctrl.unitCell
            dBoundary = ctrl.boundary
            dBondScale = ctrl.bondScale
            dRepeatX = ctrl.repeatX
            dRepeatY = ctrl.repeatY
            dRepeatZ = ctrl.repeatZ
            dFrameSpec = ctrl.frameSpec
            dFps = ctrl.fps
            dSaveFrames = ctrl.saveFrames
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: structCol.implicitHeight + 24
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: structCol
                    width: parent.width - 28
                    x: 14
                    y: 12
                    spacing: 8

                    SectionHeading { text: "Files" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Input file" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dInputFile
                            placeholderText: "MOF-5.cif"
                            onTextEdited: structureWin.dInputFile = text
                        }
                        Button {
                            text: "Browse"
                            onClicked: inputDialog.open()
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Output" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dOutputFile
                            placeholderText: "Auto (<stem>_render.png / .mp4)"
                            onTextEdited: structureWin.dOutputFile = text
                        }
                        Button {
                            text: "Browse"
                            onClicked: outputDialog.open()
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "SVG output" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dSvgOut
                            placeholderText: "Optional Line Art SVG path"
                            onTextEdited: structureWin.dSvgOut = text
                        }
                        Button {
                            text: "Browse"
                            onClicked: svgDialog.open()
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 14
                        CheckBox {
                            text: "SVG only"
                            checked: structureWin.dSvgOnly
                            onToggled: structureWin.dSvgOnly = checked
                        }
                        CheckBox {
                            text: "Save .blend"
                            checked: structureWin.dSaveBlend
                            onToggled: structureWin.dSaveBlend = checked
                        }
                        CheckBox {
                            text: "Unit cell"
                            checked: structureWin.dUnitCell
                            onToggled: structureWin.dUnitCell = checked
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        visible: structureWin.dSaveBlend
                        FormLabel { text: "Blend path" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dBlendOut
                            placeholderText: "Auto (<stem>.blend)"
                            onTextEdited: structureWin.dBlendOut = text
                        }
                    }

                    SectionHeading { text: "Periodic Boundary & Bonds" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Boundary" }
                        ComboBox {
                            id: boundaryCombo
                            Layout.fillWidth: true
                            model: ctrl.boundaryModes
                            currentIndex: Math.max(0, ctrl.boundaryModes.indexOf(structureWin.dBoundary))
                            onActivated: function(idx) { structureWin.dBoundary = ctrl.boundaryModes[idx] }
                            Binding { target: boundaryCombo; property: "currentIndex"; value: Math.max(0, ctrl.boundaryModes.indexOf(structureWin.dBoundary)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Bond scale" }
                        Slider {
                            id: bondScaleSlider
                            Layout.fillWidth: true
                            from: 0.8
                            to: 1.6
                            stepSize: 0.05
                            value: structureWin.dBondScale
                            onMoved: structureWin.dBondScale = Math.round(value * 100) / 100
                            Binding { target: bondScaleSlider; property: "value"; value: structureWin.dBondScale; when: !bondScaleSlider.pressed }
                        }
                        Label {
                            text: structureWin.dBondScale.toFixed(2)
                            Layout.preferredWidth: 38
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Repeat (a,b,c)" }
                        SpinBox {
                            from: 1; to: 10
                            value: structureWin.dRepeatX
                            Layout.fillWidth: true
                            onValueModified: structureWin.dRepeatX = value
                        }
                        SpinBox {
                            from: 1; to: 10
                            value: structureWin.dRepeatY
                            Layout.fillWidth: true
                            onValueModified: structureWin.dRepeatY = value
                        }
                        SpinBox {
                            from: 1; to: 10
                            value: structureWin.dRepeatZ
                            Layout.fillWidth: true
                            onValueModified: structureWin.dRepeatZ = value
                        }
                    }

                    SectionHeading { text: "Trajectory / Frames" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Frame slice" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dFrameSpec
                            placeholderText: "All (or e.g. 0, 0:20:2)"
                            onTextEdited: structureWin.dFrameSpec = text
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "FPS" }
                        SpinBox {
                            from: 1; to: 120
                            value: Math.round(structureWin.dFps)
                            Layout.preferredWidth: 96
                            onValueModified: structureWin.dFps = value
                        }
                        Item { Layout.fillWidth: true }
                        CheckBox {
                            text: "Save independent frames"
                            checked: structureWin.dSaveFrames
                            onToggled: structureWin.dSaveFrames = checked
                        }
                    }
                }
            }

            PopupFooter {
                errorText: structureWin.panelError
                onCancelClicked: structureWin.cancelAndClose()
                onApplyClicked: structureWin.applyDraft()
                onOkClicked: structureWin.okAndClose()
            }
        }
    }

    Window {
        id: styleWin
        objectName: "styleWin"
        transientParent: win
        title: "Style — render_atoms"
        width: 450
        height: 540
        minimumWidth: 380
        minimumHeight: 400
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dRepresentation: "ball+stick"
        property string dColorScheme: "studio"
        property string dMaterial: "shiny"
        property string dBgColor: "studio"
        property string dAtomColors: ""
        property bool dReflectMaterials: true
        property string dUiTheme: "light"

        function currentDraftMap() {
            return {
                representation: dRepresentation,
                colorScheme: dColorScheme,
                material: dMaterial,
                bgColor: dBgColor,
                atomColors: dAtomColors,
                reflectMaterials: dReflectMaterials,
                uiTheme: dUiTheme
            }
        }

        function openPanel() {
            dRepresentation = ctrl.representation
            dColorScheme = ctrl.colorScheme
            dMaterial = ctrl.material
            dBgColor = ctrl.bgColor
            dAtomColors = ctrl.atomColors
            dReflectMaterials = ctrl.reflectMaterials
            dUiTheme = ctrl.uiTheme
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: styleCol.implicitHeight + 24
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: styleCol
                    width: parent.width - 28
                    x: 14
                    y: 12
                    spacing: 10

                    SectionHeading { text: "Representation, Palette & Materials" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Representation" }
                        ComboBox {
                            id: representationCombo
                            objectName: "representationCombo"
                            Layout.fillWidth: true
                            model: ctrl.representationStyles
                            currentIndex: Math.max(0, ctrl.representationStyles.indexOf(styleWin.dRepresentation))
                            onActivated: function(idx) { styleWin.dRepresentation = ctrl.representationStyles[idx] }
                            Binding { target: representationCombo; property: "currentIndex"; value: Math.max(0, ctrl.representationStyles.indexOf(styleWin.dRepresentation)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Color scheme" }
                        ComboBox {
                            id: colorSchemeCombo
                            Layout.fillWidth: true
                            model: ctrl.colorSchemes
                            currentIndex: Math.max(0, ctrl.colorSchemes.indexOf(styleWin.dColorScheme))
                            onActivated: function(idx) { styleWin.dColorScheme = ctrl.colorSchemes[idx] }
                            Binding { target: colorSchemeCombo; property: "currentIndex"; value: Math.max(0, ctrl.colorSchemes.indexOf(styleWin.dColorScheme)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Material" }
                        ComboBox {
                            id: materialCombo
                            objectName: "materialCombo"
                            Layout.fillWidth: true
                            model: ctrl.materialPresets
                            currentIndex: Math.max(0, ctrl.materialPresets.indexOf(styleWin.dMaterial))
                            onActivated: function(idx) { styleWin.dMaterial = ctrl.materialPresets[idx] }
                            Binding { target: materialCombo; property: "currentIndex"; value: Math.max(0, ctrl.materialPresets.indexOf(styleWin.dMaterial)) }
                        }
                    }

                    SectionHeading { text: "Background" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Color" }
                        Rectangle {
                            Layout.preferredWidth: 26
                            Layout.preferredHeight: 26
                            radius: 5
                            border.color: win.t.border
                            border.width: win.t.borderWidth
                            color: win.resolveSwatchColor(styleWin.dBgColor)
                        }
                        TextField {
                            Layout.fillWidth: true
                            text: styleWin.dBgColor
                            placeholderText: "white, #1e293b, studio, transparent"
                            onTextEdited: styleWin.dBgColor = text
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Item { Layout.preferredWidth: 102 }
                        Button {
                            text: "White"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "white"
                        }
                        Button {
                            text: "Black"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "black"
                        }
                        Button {
                            text: "Studio"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "studio"
                        }
                        Button {
                            text: "Alpha"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "transparent"
                        }
                    }

                    SectionHeading { text: "Per-Element Overrides" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Atom colors" }
                        TextField {
                            Layout.fillWidth: true
                            text: styleWin.dAtomColors
                            placeholderText: "e.g. Zn=#2563eb, O=#dc2626"
                            onTextEdited: styleWin.dAtomColors = text
                        }
                    }

                    Label {
                        text: "Comma-separated EL=COLOR entries using named colors, #RRGGBB, or r,g,b."
                        font.pixelSize: 11
                        color: win.t.textMuted
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                        Layout.leftMargin: 108
                    }

                    SectionHeading { text: "Live Preview" }

                    CheckBox {
                        text: "Reflect materials in VTK preview (PBR + studio IBL)"
                        checked: styleWin.dReflectMaterials
                        onToggled: styleWin.dReflectMaterials = checked
                    }

                    SectionHeading { text: "GUI Appearance" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "GUI theme" }
                        ComboBox {
                            id: styleUiThemeCombo
                            objectName: "styleUiThemeCombo"
                            Layout.fillWidth: true
                            model: ctrl.uiThemeLabels
                            currentIndex: Math.max(0, ctrl.uiThemeNames.indexOf(styleWin.dUiTheme))
                            onActivated: function(idx) { styleWin.dUiTheme = ctrl.uiThemeNames[idx] }
                            Binding {
                                target: styleUiThemeCombo
                                property: "currentIndex"
                                value: Math.max(0, ctrl.uiThemeNames.indexOf(styleWin.dUiTheme))
                            }
                        }
                    }
                }
            }

            PopupFooter {
                errorText: styleWin.panelError
                onCancelClicked: styleWin.cancelAndClose()
                onApplyClicked: styleWin.applyDraft()
                onOkClicked: styleWin.okAndClose()
            }
        }
    }

    Window {
        id: cameraWin
        objectName: "cameraWin"
        transientParent: win
        title: "Camera — render_atoms"
        width: 450
        height: 550
        minimumWidth: 380
        minimumHeight: 420
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dProjection: "perspective"
        property double dZoom: 1.0
        property double dRx: 18.0
        property double dRy: -28.0
        property double dRz: 0.0
        property double dTx: 0.0
        property double dTy: 0.0
        property double dTz: 0.0
        property double dTransStep: 1.0
        property double dViewDirX: 0.0
        property double dViewDirY: 0.0
        property double dViewDirZ: 1.0
        property int dWidth: 1920
        property int dHeight: 1080
        property int dSamples: 96
        property bool dShowAxes: true

        function currentDraftMap() {
            return {
                projection: dProjection,
                zoom: dZoom,
                rx: dRx,
                ry: dRy,
                rz: dRz,
                tx: dTx,
                ty: dTy,
                tz: dTz,
                viewDirX: dViewDirX,
                viewDirY: dViewDirY,
                viewDirZ: dViewDirZ,
                width: dWidth,
                height: dHeight,
                samples: dSamples,
                showAxes: dShowAxes
            }
        }

        function openPanel() {
            dProjection = ctrl.projection
            dZoom = ctrl.zoom
            dRx = ctrl.rx
            dRy = ctrl.ry
            dRz = ctrl.rz
            dTx = ctrl.tx
            dTy = ctrl.ty
            dTz = ctrl.tz
            dViewDirX = ctrl.viewDirX
            dViewDirY = ctrl.viewDirY
            dViewDirZ = ctrl.viewDirZ
            dWidth = ctrl.width
            dHeight = ctrl.height
            dSamples = ctrl.samples
            dShowAxes = ctrl.showAxes
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: camCol.implicitHeight + 24
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: camCol
                    width: parent.width - 28
                    x: 14
                    y: 12
                    spacing: 8

                    SectionHeading { text: "Projection" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Mode" }
                        ComboBox {
                            id: projectionCombo
                            Layout.fillWidth: true
                            model: ctrl.projectionModes
                            currentIndex: Math.max(0, ctrl.projectionModes.indexOf(cameraWin.dProjection))
                            onActivated: function(idx) { cameraWin.dProjection = ctrl.projectionModes[idx] }
                            Binding { target: projectionCombo; property: "currentIndex"; value: Math.max(0, ctrl.projectionModes.indexOf(cameraWin.dProjection)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Zoom" }
                        Slider {
                            id: zoomSlider
                            objectName: "zoomSlider"
                            Layout.fillWidth: true
                            from: 0.25; to: 6.0; stepSize: 0.05
                            value: cameraWin.dZoom
                            onMoved: cameraWin.dZoom = Math.round(value * 100) / 100
                            Binding { target: zoomSlider; property: "value"; value: cameraWin.dZoom; when: !zoomSlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dZoom.toFixed(2)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v) && v > 0) cameraWin.dZoom = Math.max(0.25, Math.min(10.0, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v) && v > 0) cameraWin.dZoom = Math.max(0.25, Math.min(10.0, v))
                            }
                        }
                    }

                    SectionHeading { text: "Rotation (degrees)" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Rotate X" }
                        Slider {
                            id: rxSlider
                            objectName: "rxSlider"
                            Layout.fillWidth: true
                            from: -180; to: 180; stepSize: 0.5
                            value: cameraWin.dRx
                            onMoved: cameraWin.dRx = Math.round(value * 10) / 10
                            Binding { target: rxSlider; property: "value"; value: cameraWin.dRx; when: !rxSlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dRx.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRx = Math.max(-180, Math.min(180, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRx = Math.max(-180, Math.min(180, v))
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Rotate Y" }
                        Slider {
                            id: rySlider
                            objectName: "rySlider"
                            Layout.fillWidth: true
                            from: -180; to: 180; stepSize: 0.5
                            value: cameraWin.dRy
                            onMoved: cameraWin.dRy = Math.round(value * 10) / 10
                            Binding { target: rySlider; property: "value"; value: cameraWin.dRy; when: !rySlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dRy.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRy = Math.max(-180, Math.min(180, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRy = Math.max(-180, Math.min(180, v))
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Rotate Z" }
                        Slider {
                            id: rzSlider
                            objectName: "rzSlider"
                            Layout.fillWidth: true
                            from: -180; to: 180; stepSize: 0.5
                            value: cameraWin.dRz
                            onMoved: cameraWin.dRz = Math.round(value * 10) / 10
                            Binding { target: rzSlider; property: "value"; value: cameraWin.dRz; when: !rzSlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dRz.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRz = Math.max(-180, Math.min(180, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRz = Math.max(-180, Math.min(180, v))
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        FormLabel { text: "Preset" }
                        ComboBox {
                            id: orientationCombo
                            objectName: "orientationCombo"
                            Layout.fillWidth: true
                            model: ctrl.orientationPresets
                            currentIndex: 0
                            displayText: "Select: " + currentText
                            onActivated: function(idx) {
                                var preset = ctrl.orientationPresets[idx]
                                var a = ctrl.orientationAngles(preset)
                                cameraWin.dRx = a.rx; cameraWin.dRy = a.ry; cameraWin.dRz = a.rz
                                cameraWin.dViewDirX = a.viewDirX; cameraWin.dViewDirY = a.viewDirY; cameraWin.dViewDirZ = a.viewDirZ
                            }
                        }
                    }

                    SectionHeading { text: "Translation (Å)" }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        FormLabel { text: "X / Y / Z" }
                        TextField {
                            objectName: "txField"
                            Layout.fillWidth: true
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dTx.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dTx = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dTx = v
                            }
                        }
                        TextField {
                            objectName: "tyField"
                            Layout.fillWidth: true
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dTy.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dTy = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dTy = v
                            }
                        }
                        TextField {
                            objectName: "tzField"
                            Layout.fillWidth: true
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dTz.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dTz = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dTz = v
                            }
                        }
                        Button {
                            text: "0"
                            implicitWidth: 28
                            font.pixelSize: 11
                            onClicked: { cameraWin.dTx = 0; cameraWin.dTy = 0; cameraWin.dTz = 0 }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Button {
                            objectName: "transNegXBtn"
                            text: "−X"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: cameraWin.dTx = Math.round((cameraWin.dTx - cameraWin.dTransStep) * 100) / 100
                        }
                        Button {
                            objectName: "transPosXBtn"
                            text: "+X"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: cameraWin.dTx = Math.round((cameraWin.dTx + cameraWin.dTransStep) * 100) / 100
                        }
                        Button {
                            objectName: "transNegYBtn"
                            text: "−Y"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: cameraWin.dTy = Math.round((cameraWin.dTy - cameraWin.dTransStep) * 100) / 100
                        }
                        Button {
                            objectName: "transPosYBtn"
                            text: "+Y"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: cameraWin.dTy = Math.round((cameraWin.dTy + cameraWin.dTransStep) * 100) / 100
                        }
                        Button {
                            objectName: "transNegZBtn"
                            text: "−Z"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: cameraWin.dTz = Math.round((cameraWin.dTz - cameraWin.dTransStep) * 100) / 100
                        }
                        Button {
                            objectName: "transPosZBtn"
                            text: "+Z"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: cameraWin.dTz = Math.round((cameraWin.dTz + cameraWin.dTransStep) * 100) / 100
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        FormLabel { text: "Step (Å)" }
                        TextField {
                            Layout.preferredWidth: 72
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dTransStep.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v) && v > 0) cameraWin.dTransStep = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v) && v > 0) cameraWin.dTransStep = v
                            }
                        }
                        Item { Layout.fillWidth: true }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "View dir" }
                        TextField {
                            Layout.fillWidth: true
                            text: cameraWin.dViewDirX.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirX = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirX = v
                            }
                        }
                        TextField {
                            Layout.fillWidth: true
                            text: cameraWin.dViewDirY.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirY = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirY = v
                            }
                        }
                        TextField {
                            Layout.fillWidth: true
                            text: cameraWin.dViewDirZ.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirZ = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirZ = v
                            }
                        }
                    }

                    SectionHeading { text: "Resolution & Sampling" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Width × Height" }
                        SpinBox {
                            from: 64; to: 7680; stepSize: 64; editable: true
                            value: cameraWin.dWidth
                            Layout.fillWidth: true
                            onValueModified: cameraWin.dWidth = value
                        }
                        Label { text: "×"; color: win.t.textMuted }
                        SpinBox {
                            from: 64; to: 7680; stepSize: 64; editable: true
                            value: cameraWin.dHeight
                            Layout.fillWidth: true
                            onValueModified: cameraWin.dHeight = value
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Item { Layout.preferredWidth: 102 }
                        Button {
                            text: "1080p"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 1920; cameraWin.dHeight = 1080 }
                        }
                        Button {
                            text: "1440²"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 1440; cameraWin.dHeight = 1440 }
                        }
                        Button {
                            text: "2400²"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 2400; cameraWin.dHeight = 2400 }
                        }
                        Button {
                            text: "4K"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 3840; cameraWin.dHeight = 2160 }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        FormLabel { text: "Samples" }
                        SpinBox {
                            from: 1; to: 2048; stepSize: 8; editable: true
                            value: cameraWin.dSamples
                            Layout.preferredWidth: 108
                            onValueModified: cameraWin.dSamples = value
                        }
                        Button {
                            text: "32"
                            font.pixelSize: 10
                            implicitWidth: 38
                            onClicked: cameraWin.dSamples = 32
                        }
                        Button {
                            text: "64"
                            font.pixelSize: 10
                            implicitWidth: 38
                            onClicked: cameraWin.dSamples = 64
                        }
                        Button {
                            text: "128"
                            font.pixelSize: 10
                            implicitWidth: 42
                            onClicked: cameraWin.dSamples = 128
                        }
                        Button {
                            text: "256"
                            font.pixelSize: 10
                            implicitWidth: 42
                            onClicked: cameraWin.dSamples = 256
                        }
                        Item { Layout.fillWidth: true }
                    }

                    CheckBox {
                        objectName: "showAxesChk"
                        text: "Show 3D axes indicator in VTK preview"
                        font.pixelSize: 11
                        checked: cameraWin.dShowAxes
                        onToggled: cameraWin.dShowAxes = checked
                    }
                }
            }

            PopupFooter {
                errorText: cameraWin.panelError
                onCancelClicked: cameraWin.cancelAndClose()
                onApplyClicked: cameraWin.applyDraft()
                onOkClicked: cameraWin.okAndClose()
            }
        }
    }

    Window {
        id: lightsWin
        objectName: "lightsWin"
        transientParent: win
        title: "Lights — render_atoms"
        width: 480
        height: 620
        minimumWidth: 420
        minimumHeight: 460
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dLightPreset: "screen"
        property double dLightEnergy: 1.05
        property double dLightAzimuth: 0.0
        property double dLightElevation: 0.0
        property double dLightSize: 1.0
        property double dExposure: -0.15
        property string dEnvStrength: ""
        property bool dShadows: true
        property bool dReflectLights: true
        property bool dShowLights: false
        property string dKeyEnergy: ""
        property string dFillEnergy: ""
        property string dRimEnergy: ""
        property string dTopEnergy: ""
        property string dKeyColor: ""
        property string dFillColor: ""
        property string dRimColor: ""
        property string dTopColor: ""
        property string dKeyPos: ""
        property string dFillPos: ""
        property string dRimPos: ""
        property string dTopPos: ""

        function currentDraftMap() {
            return {
                lightPreset: dLightPreset,
                lightEnergy: dLightEnergy,
                lightAzimuth: dLightAzimuth,
                lightElevation: dLightElevation,
                lightSize: dLightSize,
                exposure: dExposure,
                envStrength: dEnvStrength,
                shadows: dShadows,
                reflectLights: dReflectLights,
                showLights: dShowLights,
                keyEnergy: dKeyEnergy,
                fillEnergy: dFillEnergy,
                rimEnergy: dRimEnergy,
                topEnergy: dTopEnergy,
                keyColor: dKeyColor,
                fillColor: dFillColor,
                rimColor: dRimColor,
                topColor: dTopColor,
                keyPos: dKeyPos,
                fillPos: dFillPos,
                rimPos: dRimPos,
                topPos: dTopPos
            }
        }

        function openPanel() {
            dLightPreset = ctrl.lightPreset
            dLightEnergy = ctrl.lightEnergy
            dLightAzimuth = ctrl.lightAzimuth
            dLightElevation = ctrl.lightElevation
            dLightSize = ctrl.lightSize
            dExposure = ctrl.exposure
            dEnvStrength = ctrl.envStrength
            dShadows = ctrl.shadows
            dReflectLights = ctrl.reflectLights
            dShowLights = ctrl.showLights
            dKeyEnergy = ctrl.keyEnergy
            dFillEnergy = ctrl.fillEnergy
            dRimEnergy = ctrl.rimEnergy
            dTopEnergy = ctrl.topEnergy
            dKeyColor = ctrl.keyColor
            dFillColor = ctrl.fillColor
            dRimColor = ctrl.rimColor
            dTopColor = ctrl.topColor
            dKeyPos = ctrl.keyPos
            dFillPos = ctrl.fillPos
            dRimPos = ctrl.rimPos
            dTopPos = ctrl.topPos
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: lightsCol.implicitHeight + 24
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: lightsCol
                    width: parent.width - 28
                    x: 14
                    y: 12
                    spacing: 7

                    SectionHeading { text: "Light Rig" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Preset" }
                        ComboBox {
                            id: lightPresetCombo
                            Layout.fillWidth: true
                            model: ctrl.lightPresets
                            currentIndex: Math.max(0, ctrl.lightPresets.indexOf(lightsWin.dLightPreset))
                            onActivated: function(idx) { lightsWin.dLightPreset = ctrl.lightPresets[idx] }
                            Binding { target: lightPresetCombo; property: "currentIndex"; value: Math.max(0, ctrl.lightPresets.indexOf(lightsWin.dLightPreset)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Item { Layout.preferredWidth: 102 }
                        Button {
                            text: "Screen"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "screen"
                        }
                        Button {
                            text: "Publication"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "publication"
                        }
                        Button {
                            text: "Studio"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "studio"
                        }
                        Button {
                            text: "Dramatic"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "dramatic"
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Energy" }
                        Slider {
                            id: lightEnergySlider
                            Layout.fillWidth: true
                            from: 0.0; to: 3.0; stepSize: 0.05
                            value: lightsWin.dLightEnergy
                            onMoved: lightsWin.dLightEnergy = Math.round(value * 100) / 100
                            Binding { target: lightEnergySlider; property: "value"; value: lightsWin.dLightEnergy; when: !lightEnergySlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightEnergy.toFixed(2) + "×"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Azimuth" }
                        Slider {
                            id: lightAzSlider
                            objectName: "lightAzSlider"
                            Layout.fillWidth: true
                            from: -180; to: 180; stepSize: 1
                            value: lightsWin.dLightAzimuth
                            onMoved: lightsWin.dLightAzimuth = Math.round(value * 10) / 10
                            Binding { target: lightAzSlider; property: "value"; value: lightsWin.dLightAzimuth; when: !lightAzSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightAzimuth.toFixed(0) + "°"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Elevation" }
                        Slider {
                            id: lightElSlider
                            objectName: "lightElSlider"
                            Layout.fillWidth: true
                            from: -90; to: 90; stepSize: 1
                            value: lightsWin.dLightElevation
                            onMoved: lightsWin.dLightElevation = Math.round(value * 10) / 10
                            Binding { target: lightElSlider; property: "value"; value: lightsWin.dLightElevation; when: !lightElSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightElevation.toFixed(0) + "°"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Softbox size" }
                        Slider {
                            id: lightSizeSlider
                            Layout.fillWidth: true
                            from: 0.2; to: 3.0; stepSize: 0.1
                            value: lightsWin.dLightSize
                            onMoved: lightsWin.dLightSize = Math.round(value * 100) / 100
                            Binding { target: lightSizeSlider; property: "value"; value: lightsWin.dLightSize; when: !lightSizeSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightSize.toFixed(1) + "×"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Exposure (EV)" }
                        Slider {
                            id: exposureSlider
                            Layout.fillWidth: true
                            from: -2.0; to: 2.0; stepSize: 0.05
                            value: lightsWin.dExposure
                            onMoved: lightsWin.dExposure = Math.round(value * 100) / 100
                            Binding { target: exposureSlider; property: "value"; value: lightsWin.dExposure; when: !exposureSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dExposure.toFixed(2)
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Env strength" }
                        TextField {
                            Layout.preferredWidth: 92
                            text: lightsWin.dEnvStrength
                            placeholderText: "preset"
                            onTextEdited: lightsWin.dEnvStrength = text
                        }
                        Item { Layout.fillWidth: true }
                        CheckBox {
                            text: "Cast shadows"
                            checked: lightsWin.dShadows
                            onToggled: lightsWin.dShadows = checked
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        CheckBox {
                            text: "Reflect lights in VTK"
                            font.pixelSize: 11
                            checked: lightsWin.dReflectLights
                            onToggled: lightsWin.dReflectLights = checked
                        }
                        CheckBox {
                            text: "Show light positions"
                            font.pixelSize: 11
                            checked: lightsWin.dShowLights
                            onToggled: lightsWin.dShowLights = checked
                        }
                    }

                    SectionHeading { text: "Per-Light Overrides (optional)" }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 4
                        columnSpacing: 5
                        rowSpacing: 6

                        Label { text: "Slot"; font.pixelSize: 11; color: win.t.textMuted; Layout.preferredWidth: 32 }
                        Label { text: "Energy"; font.pixelSize: 11; color: win.t.textMuted; Layout.preferredWidth: 68 }
                        Label { text: "Color"; font.pixelSize: 11; color: win.t.textMuted; Layout.fillWidth: true }
                        Label { text: "Pos (x,y,z)"; font.pixelSize: 11; color: win.t.textMuted; Layout.preferredWidth: 116 }

                        Label { text: "Key"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dKeyEnergy; placeholderText: "def"; onTextEdited: lightsWin.dKeyEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dKeyColor; placeholderText: "#ffe0b2"; onTextEdited: lightsWin.dKeyColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dKeyPos; placeholderText: "2, 1.8, 2.2"; onTextEdited: lightsWin.dKeyPos = text }

                        Label { text: "Fill"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dFillEnergy; placeholderText: "def"; onTextEdited: lightsWin.dFillEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dFillColor; placeholderText: "#80bfff"; onTextEdited: lightsWin.dFillColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dFillPos; placeholderText: "-2.2, -0.4, 1.6"; onTextEdited: lightsWin.dFillPos = text }

                        Label { text: "Rim"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dRimEnergy; placeholderText: "def"; onTextEdited: lightsWin.dRimEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dRimColor; placeholderText: "#ffffff"; onTextEdited: lightsWin.dRimColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dRimPos; placeholderText: "-1.4, 2, -2.2"; onTextEdited: lightsWin.dRimPos = text }

                        Label { text: "Top"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dTopEnergy; placeholderText: "def"; onTextEdited: lightsWin.dTopEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dTopColor; placeholderText: "#f0f7ff"; onTextEdited: lightsWin.dTopColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dTopPos; placeholderText: "0, 2.8, 0.6"; onTextEdited: lightsWin.dTopPos = text }
                    }
                }
            }

            PopupFooter {
                errorText: lightsWin.panelError
                onCancelClicked: lightsWin.cancelAndClose()
                onApplyClicked: lightsWin.applyDraft()
                onOkClicked: lightsWin.okAndClose()
            }
        }
    }

    Window {
        id: selectionsWin
        objectName: "selectionsWin"
        transientParent: win
        title: "Selections & Group Styles — render_atoms"
        width: 580
        height: 600
        minimumWidth: 500
        minimumHeight: 460
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""
        property string parseInfo: ""
        property bool parseIsError: false
        property string dAgentBackend: ctrl.agentBackend
        property var dRules: []
        property int rulesRev: 0

        Connections {
            target: ctrl
            function onAgentBackendChanged() {
                selectionsWin.dAgentBackend = ctrl.agentBackend
            }
            function onAgentParseCompleted(res) {
                if (!res || !res.ok) {
                    selectionsWin.parseInfo = (res && res.error) ? res.error : "Could not parse instruction."
                    selectionsWin.parseIsError = true
                    return
                }
                var copy = selectionsWin.cloneRules(selectionsWin.dRules)
                var added = res.rules || []
                for (var i = 0; i < added.length; i++) {
                    copy.push(added[i])
                }
                selectionsWin.setRulesList(copy)
                selectionsWin.parseInfo = "Added " + added.length + " rule" + (added.length === 1 ? "" : "s") + " (" + res.source + ")."
                selectionsWin.parseIsError = false
                selectionsWin.panelError = ""
                agentInput.text = ""
            }
        }

        function cloneRules(arr) {
            var out = []
            if (!arr) return out
            for (var i = 0; i < arr.length; i++) {
                var r = arr[i]
                out.push({
                    query: r.query !== undefined ? String(r.query) : "",
                    representation: r.representation !== undefined ? String(r.representation) : "",
                    material: r.material !== undefined ? String(r.material) : "",
                    color: r.color !== undefined ? String(r.color) : "",
                    color_scheme: r.color_scheme !== undefined ? String(r.color_scheme) : "",
                    atom_scale: r.atom_scale !== undefined ? String(r.atom_scale) : "",
                    bond_scale: r.bond_scale !== undefined ? String(r.bond_scale) : "",
                    opacity: r.opacity !== undefined ? String(r.opacity) : "",
                    polyhedron: r.polyhedron !== undefined ? Boolean(r.polyhedron) : false,
                    polyhedron_opacity: r.polyhedron_opacity !== undefined ? String(r.polyhedron_opacity) : "",
                    polyhedron_edges: r.polyhedron_edges !== undefined ? Boolean(r.polyhedron_edges) : true,
                    enabled: r.enabled !== undefined ? Boolean(r.enabled) : true,
                    name: r.name !== undefined ? String(r.name) : ""
                })
            }
            return out
        }

        function currentDraftMap() {
            return { selections: cloneRules(dRules) }
        }

        function setRulesList(newList) {
            dRules = cloneRules(newList)
            rulesRev = rulesRev + 1
        }

        function addEmptyRule() {
            var copy = cloneRules(dRules)
            copy.push({
                query: "",
                representation: "wire",
                material: "",
                color: "",
                color_scheme: "",
                atom_scale: "",
                bond_scale: "",
                opacity: "",
                polyhedron: false,
                polyhedron_opacity: "",
                polyhedron_edges: true,
                enabled: true,
                name: ""
            })
            setRulesList(copy)
        }

        function removeRuleAt(idx) {
            var copy = cloneRules(dRules)
            if (idx >= 0 && idx < copy.length) {
                copy.splice(idx, 1)
                setRulesList(copy)
            }
        }

        function moveRule(idx, delta) {
            var target = idx + delta
            var copy = cloneRules(dRules)
            if (idx < 0 || idx >= copy.length || target < 0 || target >= copy.length) return
            var tmp = copy[idx]
            copy[idx] = copy[target]
            copy[target] = tmp
            setRulesList(copy)
        }

        function updateRuleField(idx, field, value) {
            if (idx >= 0 && idx < dRules.length) {
                dRules[idx][field] = value
            }
        }

        function runAgentParse(text) {
            var cmd = String(text || "").trim()
            if (cmd === "") {
                parseInfo = "Enter a selection instruction first."
                parseIsError = true
                return false
            }
            parseInfo = "Parsing with " + selectionsWin.dAgentBackend + "..."
            parseIsError = false
            ctrl.requestAgentParse(cmd, selectionsWin.dAgentBackend)
            return true
        }

        function openPanel() {
            dRules = cloneRules(ctrl.selectionsModel)
            dAgentBackend = ctrl.agentBackend
            rulesRev = rulesRev + 1
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            parseInfo = ""
            parseIsError = false
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // Agent command bar
            Rectangle {
                Layout.fillWidth: true
                color: win.t.windowBg
                implicitHeight: agentCol.implicitHeight + 20

                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width
                    height: win.t.borderWidth
                    color: win.t.divider
                }

                ColumnLayout {
                    id: agentCol
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 6

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        TextField {
                            id: agentInput
                            objectName: "agentInput"
                            Layout.fillWidth: true
                            font.pixelSize: 12
                            enabled: !ctrl.isParsingAgent
                            placeholderText: "e.g. show the polyhedrons on the metallic nodes, or water wire"
                            onAccepted: selectionsWin.runAgentParse(text)
                        }

                        ComboBox {
                            id: agentBackendCombo
                            objectName: "agentBackendCombo"
                            Layout.preferredWidth: 108
                            implicitHeight: 30
                            font.pixelSize: 11
                            enabled: !ctrl.isParsingAgent
                            model: ctrl.agentBackends
                            currentIndex: Math.max(0, ctrl.agentBackends.indexOf(selectionsWin.dAgentBackend))
                            onActivated: function(idx) {
                                selectionsWin.dAgentBackend = ctrl.agentBackends[idx]
                            }
                        }

                        Button {
                            objectName: "parseAddBtn"
                            text: ctrl.isParsingAgent ? "Asking..." : "Parse & Add"
                            implicitHeight: 30
                            enabled: !ctrl.isParsingAgent
                            onClicked: selectionsWin.runAgentParse(agentInput.text)
                        }
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: 5

                        Label {
                            text: "Examples:"
                            font.pixelSize: 10
                            color: win.t.textMuted
                            height: 22
                            verticalAlignment: Text.AlignVCenter
                        }

                        Repeater {
                            model: [
                                { label: "Metal polyhedra", cmd: "show the polyhedrons on the metallic nodes" },
                                { label: "Water → wire", cmd: "water wire, the rest ball and stick" },
                                { label: "Atoms 1-20 → wire", cmd: "atoms 1-20 wire" },
                                { label: "Hide H", cmd: "hide hydrogens" },
                                { label: "Metals → CPK", cmd: "metals cpk" },
                                { label: "Guests → glass", cmd: "guests translucent blue glass" }
                            ]

                            Button {
                                text: modelData.label
                                implicitHeight: 22
                                font.pixelSize: 10
                                leftPadding: 7
                                rightPadding: 7
                                topPadding: 2
                                bottomPadding: 2
                                enabled: !ctrl.isParsingAgent
                                onClicked: {
                                    agentInput.text = modelData.cmd
                                    selectionsWin.runAgentParse(modelData.cmd)
                                }
                            }
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        visible: selectionsWin.parseInfo !== ""
                        text: selectionsWin.parseInfo
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                        color: selectionsWin.parseIsError ? win.t.dangerSoftText : win.t.textSecondary
                    }
                }
            }

            // Scrollable rules list
            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: width
                contentHeight: rulesCol.implicitHeight + 20
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: rulesCol
                    width: parent.width - 20
                    x: 10
                    y: 10
                    spacing: 8

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "Rules applied top → bottom (later rules override earlier ones; indices are 1-based):"
                            font.pixelSize: 11
                            color: win.t.textMuted
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }

                        Button {
                            objectName: "addRuleBtn"
                            text: "+ Add Rule"
                            implicitHeight: 26
                            font.pixelSize: 11
                            onClicked: selectionsWin.addEmptyRule()
                        }

                        Button {
                            objectName: "clearRulesBtn"
                            text: "Clear All"
                            implicitHeight: 26
                            font.pixelSize: 11
                            enabled: selectionsWin.dRules.length > 0
                            onClicked: selectionsWin.setRulesList([])
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        visible: selectionsWin.dRules.length === 0
                        color: win.t.subtleBg
                        border.color: win.t.border
                        border.width: win.t.borderWidth
                        radius: 6
                        implicitHeight: 68

                        Label {
                            anchors.centerIn: parent
                            width: parent.width - 24
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            font.pixelSize: 12
                            color: win.t.textMuted
                            text: "No selection rules yet. Type an instruction above or click + Add Rule."
                        }
                    }

                    Repeater {
                        id: rulesRepeater
                        model: selectionsWin.rulesRev >= 0 ? selectionsWin.dRules : []

                        delegate: Rectangle {
                            id: ruleCard
                            Layout.fillWidth: true
                            color: win.t.subtleBg
                            border.color: cardEnabledChk.checked ? win.t.border : win.t.divider
                            border.width: win.t.borderWidth
                            radius: 6
                            implicitHeight: cardInner.implicitHeight + 16
                            opacity: cardEnabledChk.checked ? 1.0 : 0.72

                            property int ruleIdx: index
                            property string matchText: ctrl.previewSelectionMatch(modelData.query || "")
                            property bool isInvalidMatch: matchText.indexOf("Invalid:") === 0

                            ColumnLayout {
                                id: cardInner
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 6

                                // Header row: enable, query, badge, reorder, delete
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 5

                                    CheckBox {
                                        id: cardEnabledChk
                                        checked: modelData.enabled !== undefined ? Boolean(modelData.enabled) : true
                                        padding: 0
                                        onToggled: selectionsWin.updateRuleField(ruleCard.ruleIdx, "enabled", checked)
                                    }

                                    TextField {
                                        id: cardQueryField
                                        Layout.fillWidth: true
                                        font.pixelSize: 12
                                        text: modelData.query || ""
                                        placeholderText: "water, index 1-20, element Zr, guests..."
                                        onTextEdited: {
                                            selectionsWin.updateRuleField(ruleCard.ruleIdx, "query", text)
                                            ruleCard.matchText = ctrl.previewSelectionMatch(text)
                                        }
                                    }

                                    Rectangle {
                                        visible: ruleCard.matchText !== ""
                                        color: ruleCard.isInvalidMatch ? win.t.dangerSoftBg : win.t.windowBg
                                        border.color: ruleCard.isInvalidMatch ? win.t.dangerSoftBorder : win.t.border
                                        border.width: win.t.borderWidth
                                        radius: 4
                                        implicitHeight: 24
                                        implicitWidth: Math.min(140, badgeLbl.implicitWidth + 12)

                                        Label {
                                            id: badgeLbl
                                            anchors.centerIn: parent
                                            width: Math.min(128, implicitWidth)
                                            elide: Text.ElideRight
                                            font.pixelSize: 10
                                            color: ruleCard.isInvalidMatch ? win.t.dangerSoftText : win.t.textSecondary
                                            text: ruleCard.matchText
                                            ToolTip.visible: badgeMa.containsMouse && ruleCard.isInvalidMatch
                                            ToolTip.text: ruleCard.matchText
                                        }

                                        MouseArea {
                                            id: badgeMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            acceptedButtons: Qt.NoButton
                                        }
                                    }

                                    Button {
                                        text: "↑"
                                        implicitWidth: 24
                                        implicitHeight: 24
                                        padding: 0
                                        enabled: ruleCard.ruleIdx > 0
                                        onClicked: selectionsWin.moveRule(ruleCard.ruleIdx, -1)
                                    }

                                    Button {
                                        text: "↓"
                                        implicitWidth: 24
                                        implicitHeight: 24
                                        padding: 0
                                        enabled: ruleCard.ruleIdx < selectionsWin.dRules.length - 1
                                        onClicked: selectionsWin.moveRule(ruleCard.ruleIdx, 1)
                                    }

                                    Button {
                                        text: "×"
                                        implicitWidth: 24
                                        implicitHeight: 24
                                        padding: 0
                                        onClicked: selectionsWin.removeRuleAt(ruleCard.ruleIdx)
                                    }
                                }

                                // Override controls row 1
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 4
                                    columnSpacing: 6
                                    rowSpacing: 4

                                    Label { text: "Rep"; font.pixelSize: 10; color: win.t.textMuted }
                                    Label { text: "Material"; font.pixelSize: 10; color: win.t.textMuted }
                                    Label { text: "Color"; font.pixelSize: 10; color: win.t.textMuted }
                                    Label { text: "Scheme"; font.pixelSize: 10; color: win.t.textMuted }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        implicitHeight: 26
                                        font.pixelSize: 11
                                        model: ctrl.selectionRepresentationStyles
                                        currentIndex: Math.max(0, ctrl.selectionRepresentationStyles.indexOf(modelData.representation || ""))
                                        displayText: currentText === "" ? "(default)" : currentText
                                        onActivated: function(idx) {
                                            selectionsWin.updateRuleField(ruleCard.ruleIdx, "representation", ctrl.selectionRepresentationStyles[idx])
                                        }
                                    }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        implicitHeight: 26
                                        font.pixelSize: 11
                                        model: ctrl.selectionMaterialStyles
                                        currentIndex: Math.max(0, ctrl.selectionMaterialStyles.indexOf(modelData.material || ""))
                                        displayText: currentText === "" ? "(default)" : currentText
                                        onActivated: function(idx) {
                                            selectionsWin.updateRuleField(ruleCard.ruleIdx, "material", ctrl.selectionMaterialStyles[idx])
                                        }
                                    }

                                    TextField {
                                        Layout.fillWidth: true
                                        implicitHeight: 26
                                        font.pixelSize: 11
                                        text: modelData.color || ""
                                        placeholderText: "e.g. blue / #2563eb"
                                        onTextEdited: selectionsWin.updateRuleField(ruleCard.ruleIdx, "color", text)
                                    }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        implicitHeight: 26
                                        font.pixelSize: 11
                                        model: ctrl.selectionColorSchemes
                                        currentIndex: Math.max(0, ctrl.selectionColorSchemes.indexOf(modelData.color_scheme || ""))
                                        displayText: currentText === "" ? "(default)" : currentText
                                        onActivated: function(idx) {
                                            selectionsWin.updateRuleField(ruleCard.ruleIdx, "color_scheme", ctrl.selectionColorSchemes[idx])
                                        }
                                    }
                                }

                                // Override controls row 2: scales & opacity
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    Label { text: "Atom ×"; font.pixelSize: 10; color: win.t.textMuted }
                                    TextField {
                                        Layout.preferredWidth: 58
                                        implicitHeight: 24
                                        font.pixelSize: 11
                                        text: modelData.atom_scale || ""
                                        placeholderText: "1.0"
                                        onTextEdited: selectionsWin.updateRuleField(ruleCard.ruleIdx, "atom_scale", text)
                                    }

                                    Label { text: "Bond ×"; font.pixelSize: 10; color: win.t.textMuted }
                                    TextField {
                                        Layout.preferredWidth: 58
                                        implicitHeight: 24
                                        font.pixelSize: 11
                                        text: modelData.bond_scale || ""
                                        placeholderText: "1.0"
                                        onTextEdited: selectionsWin.updateRuleField(ruleCard.ruleIdx, "bond_scale", text)
                                    }

                                    Label { text: "Opacity"; font.pixelSize: 10; color: win.t.textMuted }
                                    Slider {
                                        id: opSlider
                                        Layout.fillWidth: true
                                        from: 0.05
                                        to: 1.0
                                        stepSize: 0.05
                                        value: (modelData.opacity !== undefined && modelData.opacity !== "") ? Number(modelData.opacity) : 1.0
                                        onMoved: {
                                            var valStr = value >= 0.995 ? "" : value.toFixed(2)
                                            selectionsWin.updateRuleField(ruleCard.ruleIdx, "opacity", valStr)
                                            opValLbl.text = value >= 0.995 ? "def" : Math.round(value * 100) + "%"
                                        }
                                    }
                                    Label {
                                        id: opValLbl
                                        Layout.preferredWidth: 34
                                        horizontalAlignment: Text.AlignRight
                                        font.pixelSize: 10
                                        color: win.t.textSecondary
                                        text: (modelData.opacity !== undefined && modelData.opacity !== "") ? (Math.round(Number(modelData.opacity) * 100) + "%") : "def"
                                    }
                                }

                                // Override controls row 3: coordination polyhedra
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    CheckBox {
                                        id: cardPolyChk
                                        text: "Polyhedra"
                                        font.pixelSize: 11
                                        padding: 0
                                        checked: Boolean(modelData.polyhedron)
                                        onToggled: selectionsWin.updateRuleField(ruleCard.ruleIdx, "polyhedron", checked)
                                    }

                                    CheckBox {
                                        text: "Edges"
                                        font.pixelSize: 11
                                        padding: 0
                                        enabled: cardPolyChk.checked
                                        checked: modelData.polyhedron_edges !== undefined ? Boolean(modelData.polyhedron_edges) : true
                                        onToggled: selectionsWin.updateRuleField(ruleCard.ruleIdx, "polyhedron_edges", checked)
                                    }

                                    Label {
                                        text: "Poly opacity"
                                        font.pixelSize: 10
                                        color: cardPolyChk.checked ? win.t.textMuted : win.t.placeholderText
                                    }

                                    Slider {
                                        id: polyOpSlider
                                        Layout.fillWidth: true
                                        from: 0.10
                                        to: 1.0
                                        stepSize: 0.05
                                        enabled: cardPolyChk.checked
                                        value: (modelData.polyhedron_opacity !== undefined && modelData.polyhedron_opacity !== "") ? Number(modelData.polyhedron_opacity) : 0.45
                                        onMoved: {
                                            selectionsWin.updateRuleField(ruleCard.ruleIdx, "polyhedron_opacity", value.toFixed(2))
                                            polyOpValLbl.text = Math.round(value * 100) + "%"
                                        }
                                    }

                                    Label {
                                        id: polyOpValLbl
                                        Layout.preferredWidth: 34
                                        horizontalAlignment: Text.AlignRight
                                        font.pixelSize: 10
                                        color: cardPolyChk.checked ? win.t.textSecondary : win.t.placeholderText
                                        text: (modelData.polyhedron_opacity !== undefined && modelData.polyhedron_opacity !== "") ? (Math.round(Number(modelData.polyhedron_opacity) * 100) + "%") : "45%"
                                    }
                                }
                            }
                        }
                    }
                }
            }

            PopupFooter {
                errorText: selectionsWin.panelError
                onCancelClicked: selectionsWin.cancelAndClose()
                onApplyClicked: selectionsWin.applyDraft()
                onOkClicked: selectionsWin.okAndClose()
            }
        }
    }

    Window {
        id: recipeWin
        objectName: "recipeWin"
        transientParent: win
        title: "Scene Recipe Tape — render_atoms"
        width: 600
        height: 640
        minimumWidth: 500
        minimumHeight: 460
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origRecipeSession: ({})
        property var dLoadedBaseConfig: null
        property bool appliedInSession: false
        property string panelError: ""
        property string parseInfo: ""
        property bool parseIsError: false
        property string dBackend: ctrl.agentBackend
        property var dSteps: []
        property int stepsRev: 0

        Connections {
            target: ctrl
            function onAgentBackendChanged() {
                recipeWin.dBackend = ctrl.agentBackend
            }
            function onRecipeParseCompleted(res) {
                if (!res || !res.ok || !res.step) {
                    recipeWin.parseInfo = (res && res.error) ? res.error : "Could not compile instruction."
                    recipeWin.parseIsError = true
                    return
                }
                var copy = recipeWin.cloneSteps(recipeWin.dSteps)
                copy.push(recipeWin.cloneOneStep(res.step))
                recipeWin.setStepsList(copy)
                recipeWin.parseInfo = "Added step (" + (res.source || "local") + "). Click Apply/OK to evaluate."
                recipeWin.parseIsError = false
                recipeWin.panelError = ""
                recipeInput.text = ""
            }
        }

        function cloneOneStep(s) {
            return {
                id: s.id !== undefined ? String(s.id) : ("s" + Math.floor(Math.random() * 100000)),
                intent: s.intent !== undefined ? String(s.intent) : "",
                enabled: s.enabled !== undefined ? Boolean(s.enabled) : true,
                source: s.source !== undefined ? String(s.source) : "local",
                patch: (s.patch && typeof s.patch === "object") ? s.patch : ({}),
                patch_json: s.patch_json !== undefined ? String(s.patch_json) : JSON.stringify(s.patch || {}, null, 2),
                summary: s.summary !== undefined ? String(s.summary) : "",
                expanded: s.expanded !== undefined ? Boolean(s.expanded) : false
            }
        }

        function cloneSteps(arr) {
            var out = []
            if (!arr) return out
            for (var i = 0; i < arr.length; i++) {
                out.push(cloneOneStep(arr[i]))
            }
            return out
        }

        function setStepsList(newList) {
            dSteps = cloneSteps(newList)
            stepsRev = stepsRev + 1
        }

        function updateStepField(idx, field, val) {
            if (idx < 0 || idx >= dSteps.length) return
            if (field === "intent" || field === "patch_json") {
                // Mutate in place so Repeater delegates are NOT destroyed while typing.
                dSteps[idx][field] = val
                return
            }
            var copy = cloneSteps(dSteps)
            copy[idx][field] = val
            dSteps = copy
        }

        function removeStepAt(idx) {
            var copy = cloneSteps(dSteps)
            if (idx >= 0 && idx < copy.length) {
                copy.splice(idx, 1)
                setStepsList(copy)
            }
        }

        function moveStep(idx, delta) {
            var target = idx + delta
            var copy = cloneSteps(dSteps)
            if (idx < 0 || idx >= copy.length || target < 0 || target >= copy.length) return
            var tmp = copy[idx]
            copy[idx] = copy[target]
            copy[target] = tmp
            setStepsList(copy)
        }

        function openPanel() {
            origRecipeSession = ctrl.snapshotRecipeSession()
            dLoadedBaseConfig = null
            appliedInSession = false
            panelError = ""
            parseInfo = ""
            parseIsError = false
            dBackend = ctrl.agentBackend
            setStepsList(ctrl.recipeStepsModel)
            visible = true
            raise()
            requestActivate()
        }

        function applyDraft() {
            var expandedById = ({})
            for (var i = 0; i < dSteps.length; i++) {
                expandedById[String(dSteps[i].id || i)] = Boolean(dSteps[i].expanded)
            }
            var ok = false
            if (dLoadedBaseConfig && typeof dLoadedBaseConfig === "object") {
                ok = ctrl.applyRecipeSteps(dSteps, dLoadedBaseConfig)
            } else {
                ok = ctrl.applyRecipeSteps(dSteps)
            }
            if (!ok) {
                panelError = ctrl.errorText
                return false
            }
            dLoadedBaseConfig = null
            var refreshed = cloneSteps(ctrl.recipeStepsModel)
            for (var j = 0; j < refreshed.length; j++) {
                var key = String(refreshed[j].id || j)
                if (expandedById[key] !== undefined) {
                    refreshed[j].expanded = expandedById[key]
                }
            }
            setStepsList(refreshed)
            appliedInSession = true
            panelError = ""
            return true
        }

        function okAndClose() {
            if (!applyDraft()) return
            visible = false
        }

        function cancelAndClose() {
            ctrl.cancelRecipeParse()
            if (appliedInSession) {
                ctrl.restoreRecipeSession(origRecipeSession)
            }
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        FileDialog {
            id: loadRecipeDialog
            title: "Load Scene Recipe Tape"
            nameFilters: ["Recipe files (*.yaml *.yml *.json)", "All files (*)"]
            onAccepted: {
                var res = ctrl.parseRecipeFile(selectedFile)
                if (!res || !res.ok) {
                    recipeWin.panelError = (res && res.error) ? res.error : "Failed to load recipe."
                    return
                }
                recipeWin.dLoadedBaseConfig = (res.base_config && typeof res.base_config === "object") ? res.base_config : null
                recipeWin.setStepsList(res.steps || [])
                recipeWin.parseInfo = "Loaded " + (res.steps ? res.steps.length : 0) + " step(s). Click Apply/OK to replay."
                recipeWin.parseIsError = false
                recipeWin.panelError = ""
            }
        }

        FileDialog {
            id: saveRecipeDialog
            title: "Save Scene Recipe Tape"
            fileMode: FileDialog.SaveFile
            nameFilters: ["YAML recipe (*.yaml *.yml)", "JSON recipe (*.json)"]
            onAccepted: {
                if (!recipeWin.applyDraft()) {
                    return
                }
                if (!ctrl.saveRecipe(selectedFile)) {
                    recipeWin.panelError = ctrl.errorText
                    return
                }
                recipeWin.parseInfo = "Saved recipe tape."
                recipeWin.parseIsError = false
                recipeWin.panelError = ""
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 10

            Label {
                text: "Build an editable, replayable sequence of scene edits using natural language or inline JSON patches."
                font.pixelSize: 11
                color: win.t.textMuted
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }

            // Command bar
            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                TextField {
                    id: recipeInput
                    objectName: "recipeInput"
                    Layout.fillWidth: true
                    placeholderText: "e.g. look down c*, dramatic lighting, metal polyhedra"
                    font.pixelSize: 12
                    enabled: !ctrl.isParsingRecipe
                    onAccepted: {
                        if (text.trim() !== "") {
                            recipeWin.parseInfo = ""
                            ctrl.requestRecipeStep(text, recipeWin.dBackend)
                        }
                    }
                }

                ComboBox {
                    id: recipeBackendCombo
                    objectName: "recipeBackendCombo"
                    Layout.preferredWidth: 110
                    font.pixelSize: 11
                    model: ctrl.agentBackends
                    currentIndex: Math.max(0, ctrl.agentBackends.indexOf(recipeWin.dBackend))
                    onActivated: function(idx) {
                        recipeWin.dBackend = ctrl.agentBackends[idx]
                    }
                }

                Button {
                    id: recipeAddBtn
                    objectName: "recipeAddBtn"
                    text: ctrl.isParsingRecipe ? "Asking..." : "Add Step"
                    font.pixelSize: 11
                    enabled: !ctrl.isParsingRecipe && recipeInput.text.trim() !== ""
                    onClicked: {
                        recipeWin.parseInfo = ""
                        ctrl.requestRecipeStep(recipeInput.text, recipeWin.dBackend)
                    }
                }
            }

            Label {
                visible: recipeWin.parseInfo !== ""
                text: recipeWin.parseInfo
                font.pixelSize: 11
                color: recipeWin.parseIsError ? win.t.errorText : win.t.accent
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }

            // Quick example chips
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: [
                        "look down c*",
                        "publication preset",
                        "dramatic lighting, shadows on",
                        "shift right 2",
                        "hide unit cell",
                        "4k, 128 samples",
                        "show polyhedra on metals",
                        "make linkers wire"
                    ]
                    Button {
                        text: modelData
                        font.pixelSize: 10
                        padding: 4
                        leftPadding: 8
                        rightPadding: 8
                        onClicked: {
                            recipeInput.text = modelData
                            recipeWin.parseInfo = ""
                            ctrl.requestRecipeStep(modelData, recipeWin.dBackend)
                        }
                    }
                }
            }

            // Tape actions row
            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                Button {
                    objectName: "snapBaseBtn"
                    text: "Snap Base"
                    font.pixelSize: 11
                    onClicked: {
                        ctrl.resetRecipeBase()
                        recipeWin.appliedInSession = true
                        recipeWin.parseInfo = "Captured current scene as recipe base."
                        recipeWin.parseIsError = false
                    }
                }

                Button {
                    text: "Load Recipe..."
                    font.pixelSize: 11
                    onClicked: loadRecipeDialog.open()
                }

                Button {
                    text: "Save Recipe..."
                    font.pixelSize: 11
                    enabled: ctrl.recipeStepCount > 0 || recipeWin.dSteps.length > 0
                    onClicked: saveRecipeDialog.open()
                }

                Item { Layout.fillWidth: true }

                Button {
                    text: "Clear Tape"
                    font.pixelSize: 11
                    enabled: recipeWin.dSteps.length > 0
                    onClicked: {
                        recipeWin.setStepsList([])
                        recipeWin.dLoadedBaseConfig = null
                        recipeWin.parseInfo = "Tape cleared. Click Apply/OK to commit."
                        recipeWin.parseIsError = false
                    }
                }
            }

            // Vertical step cards
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: win.t.windowBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 4

                Label {
                    anchors.centerIn: parent
                    visible: recipeWin.dSteps.length === 0
                    text: "No recipe steps yet.\nType an instruction above or click an example chip."
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 12
                    color: win.t.textMuted
                }

                ScrollView {
                    id: recipeStepsScroll
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    visible: recipeWin.dSteps.length > 0

                    ColumnLayout {
                        width: recipeStepsScroll.availableWidth
                        spacing: 6

                        Repeater {
                            model: recipeWin.dSteps

                            Rectangle {
                                id: stepCard
                                property int stepIdx: index
                                Layout.fillWidth: true
                                implicitHeight: cardCol.implicitHeight + 16
                                color: win.t.subtleBg
                                border.color: modelData.enabled ? win.t.border : win.t.divider
                                border.width: win.t.borderWidth
                                radius: 6
                                opacity: modelData.enabled ? 1.0 : 0.65

                                ColumnLayout {
                                    id: cardCol
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.margins: 8
                                    spacing: 6

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6

                                        CheckBox {
                                            checked: Boolean(modelData.enabled)
                                            onToggled: recipeWin.updateStepField(stepCard.stepIdx, "enabled", checked)
                                        }

                                        TextField {
                                            Layout.fillWidth: true
                                            text: String(modelData.intent || "")
                                            font.pixelSize: 11
                                            onTextEdited: recipeWin.updateStepField(stepCard.stepIdx, "intent", text)
                                        }

                                        Rectangle {
                                            color: win.t.subtleBg
                                            border.color: win.t.border
                                            border.width: win.t.borderWidth
                                            radius: 3
                                            implicitWidth: srcLbl.implicitWidth + 10
                                            implicitHeight: 20
                                            Label {
                                                id: srcLbl
                                                anchors.centerIn: parent
                                                text: String(modelData.source || "local")
                                                font.pixelSize: 9
                                                color: win.t.textMuted
                                            }
                                        }

                                        Button {
                                            text: "↑"
                                            implicitWidth: 26
                                            implicitHeight: 24
                                            enabled: stepCard.stepIdx > 0
                                            onClicked: recipeWin.moveStep(stepCard.stepIdx, -1)
                                        }

                                        Button {
                                            text: "↓"
                                            implicitWidth: 26
                                            implicitHeight: 24
                                            enabled: stepCard.stepIdx < recipeWin.dSteps.length - 1
                                            onClicked: recipeWin.moveStep(stepCard.stepIdx, 1)
                                        }

                                        Button {
                                            text: "×"
                                            implicitWidth: 26
                                            implicitHeight: 24
                                            onClicked: recipeWin.removeStepAt(stepCard.stepIdx)
                                        }
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8

                                        Label {
                                            Layout.fillWidth: true
                                            text: String(modelData.summary || "")
                                            font.pixelSize: 10
                                            color: win.t.textSecondary
                                            elide: Text.ElideRight
                                        }

                                        Button {
                                            text: modelData.expanded ? "Hide JSON" : "Edit JSON"
                                            font.pixelSize: 10
                                            implicitHeight: 22
                                            onClicked: {
                                                var copy = recipeWin.cloneSteps(recipeWin.dSteps)
                                                copy[stepCard.stepIdx].expanded = !copy[stepCard.stepIdx].expanded
                                                recipeWin.setStepsList(copy)
                                            }
                                        }
                                    }

                                    ScrollView {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 96
                                        visible: Boolean(modelData.expanded)
                                        clip: true

                                        TextArea {
                                            text: String(modelData.patch_json || "{}")
                                            font.family: "monospace"
                                            font.pixelSize: 11
                                            wrapMode: TextEdit.NoWrap
                                            onTextChanged: {
                                                if (activeFocus) {
                                                    recipeWin.updateStepField(stepCard.stepIdx, "patch_json", text)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            PopupFooter {
                errorText: recipeWin.panelError
                onCancelClicked: recipeWin.cancelAndClose()
                onApplyClicked: recipeWin.applyDraft()
                onOkClicked: recipeWin.okAndClose()
            }
        }
    }

    Window {
        id: editWin
        objectName: "editWin"
        transientParent: win
        title: "Structure Editor — render_atoms"
        width: 640
        height: 760
        minimumWidth: 540
        minimumHeight: 560
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origEditSession: ({})
        property var dOps: []
        property int opsRev: 0
        property string panelError: ""
        property string saveInfo: ""
        property bool saveIsError: false
        property bool queryDirty: false
        property string dBackend: ctrl.agentBackend
        property string aiInfo: ""
        property bool aiIsError: false
        property bool showApiSettings: false

        function syncApiInputsFromCtrl() {
            if (editApiKeyInput.text !== ctrl.agentApiKey) editApiKeyInput.text = ctrl.agentApiKey
            if (editModelInput.text !== ctrl.agentModel) editModelInput.text = ctrl.agentModel
            if (editBaseUrlInput.text !== ctrl.agentBaseUrl) editBaseUrlInput.text = ctrl.agentBaseUrl
        }

        Connections {
            target: ctrl
            function onPickedAtomsChanged() {
                editWin.queryDirty = false
            }
            function onAgentCredsChanged() {
                editWin.syncApiInputsFromCtrl()
            }
            function onAgentBackendChanged() {
                editWin.dBackend = ctrl.agentBackend
                editWin.syncApiInputsFromCtrl()
            }
            function onEditAgentCancelled() {
                editWin.aiIsError = false
                editWin.aiInfo = ""
            }
            function onEditAgentCompleted(res) {
                if (!res || !res.ok) {
                    editWin.aiIsError = true
                    editWin.aiInfo = (res && res.error) ? String(res.error) : "Edit assistant failed."
                    return
                }
                if (String(res.mode) === "select") {
                    editQueryInput.text = String(res.query || "")
                    editWin.queryDirty = false
                    var sel = ctrl.selectAtomsByQuery(editQueryInput.text)
                    if (!sel || !sel.ok) {
                        editWin.aiIsError = true
                        editWin.aiInfo = (sel && sel.error) ? String(sel.error) : "Selection failed."
                    } else {
                        editWin.aiIsError = false
                        var explS = String(res.explanation || "")
                        editWin.aiInfo = "[" + String(res.source || "local") + "] Selected "
                            + Number(res.count || 0) + " atom(s)" + (explS ? (": " + explS) : "")
                    }
                    return
                }
                var newOps = editWin.cloneOps(res.ops || [])
                var cand = Boolean(res.clear_ops) ? newOps : editWin.cloneOps(editWin.dOps).concat(newOps)
                var ok = editWin.commitCandidateOps(cand, "")
                if (!ok) {
                    editWin.aiIsError = true
                    editWin.aiInfo = editWin.panelError || "Failed to apply AI edit operations."
                } else {
                    editWin.aiIsError = false
                    var explE = String(res.explanation || "")
                    editWin.aiInfo = "[" + String(res.source || "local") + "] Applied "
                        + newOps.length + " op(s)" + (explE ? (": " + explE) : "")
                }
            }
        }

        function cloneOneOp(o) {
            var pos = null
            if (o.position && o.position.length === 3) {
                pos = [Number(o.position[0]), Number(o.position[1]), Number(o.position[2])]
            }
            var rot = [0.0, 0.0, 0.0]
            if (o.rotation_deg && o.rotation_deg.length === 3) {
                rot = [Number(o.rotation_deg[0]), Number(o.rotation_deg[1]), Number(o.rotation_deg[2])]
            }
            return {
                op: o.op !== undefined ? String(o.op) : "delete",
                query: (o.query !== undefined && o.query !== null) ? String(o.query) : null,
                element: (o.element !== undefined && o.element !== null) ? String(o.element) : null,
                molecule: (o.molecule !== undefined && o.molecule !== null) ? String(o.molecule) : null,
                molecule_source: o.molecule_source !== undefined ? String(o.molecule_source) : "auto",
                group: (o.group !== undefined && o.group !== null) ? String(o.group) : null,
                group_source: o.group_source !== undefined ? String(o.group_source) : "auto",
                dihedral_deg: o.dihedral_deg !== undefined ? Number(o.dihedral_deg) : 0.0,
                position: pos,
                coord_mode: o.coord_mode !== undefined ? String(o.coord_mode) : "cartesian",
                rotation_deg: rot,
                wrap: o.wrap !== undefined ? Boolean(o.wrap) : true,
                enabled: o.enabled !== undefined ? Boolean(o.enabled) : true,
                name: o.name !== undefined ? String(o.name) : "",
                summary: o.summary !== undefined ? String(o.summary) : ""
            }
        }

        function cloneOps(arr) {
            var out = []
            if (!arr) return out
            for (var i = 0; i < arr.length; i++) {
                out.push(cloneOneOp(arr[i]))
            }
            return out
        }

        function setOpsList(newList) {
            dOps = cloneOps(newList)
            opsRev = opsRev + 1
        }

        function commitCandidateOps(cand, successMsg) {
            var ok = ctrl.applyStructureOps(cand)
            if (!ok) {
                panelError = ctrl.errorText
                return false
            }
            setOpsList(ctrl.structureOpsModel)
            panelError = ""
            if (successMsg !== undefined && successMsg !== null) {
                saveInfo = String(successMsg)
                saveIsError = false
            }
            return true
        }

        function openPanel() {
            origEditSession = ctrl.snapshotEditSession()
            panelError = ""
            saveInfo = ""
            saveIsError = false
            queryDirty = false
            dBackend = ctrl.agentBackend
            aiInfo = ""
            aiIsError = false
            showApiSettings = false
            syncApiInputsFromCtrl()
            setOpsList(ctrl.structureOpsModel)
            visible = true
            raise()
            requestActivate()
        }

        function applyDraft() {
            return commitCandidateOps(dOps, "")
        }

        function okAndClose() {
            if (!applyDraft()) return
            visible = false
        }

        function cancelAndClose() {
            ctrl.cancelEditAgent()
            ctrl.restoreEditSession(origEditSession)
            panelError = ""
            visible = false
        }

        function parseTriplet(sx, sy, sz, label) {
            var x = Number(String(sx).trim())
            var y = Number(String(sy).trim())
            var z = Number(String(sz).trim())
            if (String(sx).trim() === "" || String(sy).trim() === "" || String(sz).trim() === ""
                    || isNaN(x) || isNaN(y) || isNaN(z)
                    || !isFinite(x) || !isFinite(y) || !isFinite(z)) {
                panelError = label + " must be three finite numbers."
                return null
            }
            return [x, y, z]
        }

        function activeQuickQuery() {
            var typed = String(editQueryInput.text || "").trim()
            if (ctrl.pickedAtomCount > 0 && !editWin.queryDirty) return ctrl.pickedIndexQuery
            return typed
        }

        function doQuickDelete() {
            var q = activeQuickQuery()
            if (!q) {
                panelError = "Pick atoms in the viewport or enter a selection query first."
                return false
            }
            var op = { op: "delete", query: q, enabled: true }
            var chk = ctrl.validateStructureOp(op)
            if (!chk || !chk.ok) {
                panelError = (chk && chk.error) ? chk.error : "Invalid delete operation."
                return false
            }
            var cand = cloneOps(dOps)
            cand.push(cloneOneOp(chk.op))
            return commitCandidateOps(cand, "Deleted: " + q)
        }

        function doQuickSubstitute() {
            var q = activeQuickQuery()
            if (!q) {
                panelError = "Pick atoms in the viewport or enter a selection query first."
                return false
            }
            var el = String(editSubElemInput.text || "").trim()
            if (!el) {
                panelError = "Enter a target element symbol (e.g. Co)."
                return false
            }
            var op = { op: "substitute", query: q, element: el, enabled: true }
            var chk = ctrl.validateStructureOp(op)
            if (!chk || !chk.ok) {
                panelError = (chk && chk.error) ? chk.error : "Invalid substitute operation."
                return false
            }
            var cand = cloneOps(dOps)
            cand.push(cloneOneOp(chk.op))
            return commitCandidateOps(cand, "Substituted " + q + " -> " + chk.op.element)
        }

        function doQuickReplaceGroup() {
            var q = activeQuickQuery()
            if (!q) {
                panelError = "Pick atoms in the viewport or enter a selection query first."
                return false
            }
            var grp = String(editGroupCombo.editText || "").trim()
            if (!grp) {
                panelError = "Enter a functional group name or fragment file path (e.g. NH2)."
                return false
            }
            var rawDih = String(editGroupDihedral.text || "").trim()
            var dih = rawDih === "" ? 0.0 : Number(rawDih)
            if (isNaN(dih) || !isFinite(dih)) {
                panelError = "Dihedral angle must be a finite number."
                return false
            }
            var op = {
                op: "replace_group",
                query: q,
                group: grp,
                group_source: "auto",
                dihedral_deg: dih,
                wrap: true,
                enabled: true
            }
            var chk = ctrl.validateStructureOp(op)
            if (!chk || !chk.ok) {
                panelError = (chk && chk.error) ? chk.error : "Invalid replace_group operation."
                return false
            }
            var cand = cloneOps(dOps)
            cand.push(cloneOneOp(chk.op))
            return commitCandidateOps(cand, "Replaced " + q + " -> " + chk.op.group)
        }

        function runEditAgent(mode) {
            var instr = String(editAiInput.text || "").trim()
            if (!instr) {
                aiIsError = true
                aiInfo = "Enter a natural-language selection or edit instruction."
                return
            }
            aiIsError = false
            aiInfo = mode === "select" ? "Resolving selection..." : "Planning edit operation(s)..."
            ctrl.requestEditAgent(instr, mode, dBackend)
        }

        function doAddFromForm() {
            var pos = parseTriplet(editPosX.text, editPosY.text, editPosZ.text, "Position")
            if (!pos) return false
            var mode = String(editCoordModeCombo.currentText || "cartesian")
            var anchor = null
            if (mode === "relative") {
                anchor = String(editAnchorQueryInput.text || "").trim()
                if (!anchor) {
                    panelError = "Relative placement requires an anchor query (or click Use Picked)."
                    return false
                }
            }
            var kindIdx = editAddKindCombo.currentIndex
            var op = null
            if (kindIdx === 0) {
                var el = String(editAddElemInput.text || "").trim()
                op = {
                    op: "add_atom",
                    element: el,
                    position: pos,
                    coord_mode: mode,
                    query: anchor,
                    wrap: editWrapChk.checked,
                    enabled: true
                }
            } else {
                var rot = parseTriplet(editRotX.text, editRotY.text, editRotZ.text, "Rotation")
                if (!rot) return false
                var molSpec = (kindIdx === 1)
                    ? String(editAddMolCombo.editText || "").trim()
                    : String(editAddFileInput.text || "").trim()
                var molSrc = (kindIdx === 1) ? "ase" : "file"
                op = {
                    op: "add_molecule",
                    molecule: molSpec,
                    molecule_source: molSrc,
                    position: pos,
                    coord_mode: mode,
                    query: anchor,
                    rotation_deg: rot,
                    wrap: editWrapChk.checked,
                    enabled: true
                }
            }
            var chk = ctrl.validateStructureOp(op)
            if (!chk || !chk.ok) {
                panelError = (chk && chk.error) ? chk.error : "Invalid add operation."
                return false
            }
            var cand = cloneOps(dOps)
            cand.push(cloneOneOp(chk.op))
            return commitCandidateOps(cand, "Added: " + chk.summary)
        }

        function toggleOpEnabled(idx, val) {
            var cand = cloneOps(dOps)
            if (idx < 0 || idx >= cand.length) return false
            cand[idx].enabled = Boolean(val)
            return commitCandidateOps(cand, "")
        }

        function moveOp(idx, delta) {
            var target = idx + delta
            var cand = cloneOps(dOps)
            if (idx < 0 || idx >= cand.length || target < 0 || target >= cand.length) return false
            var tmp = cand[idx]
            cand[idx] = cand[target]
            cand[target] = tmp
            return commitCandidateOps(cand, "")
        }

        function removeOpAt(idx) {
            var cand = cloneOps(dOps)
            if (idx < 0 || idx >= cand.length) return false
            cand.splice(idx, 1)
            return commitCandidateOps(cand, "")
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        FileDialog {
            id: browseMolDialog
            title: "Select Molecule / Fragment File"
            nameFilters: ["Structure files (*.xyz *.extxyz *.cif *.mol *.mol2 *.pdb *.sdf)", "All files (*)"]
            onAccepted: {
                editAddFileInput.text = ctrl.urlToPath(selectedFile)
            }
        }

        FileDialog {
            id: saveStructureDialog
            fileMode: FileDialog.SaveFile
            title: "Save Edited Structure As"
            nameFilters: ["CIF (*.cif)", "EXTXYZ (*.extxyz)", "XYZ (*.xyz)", "POSCAR (*POSCAR* *.vasp)", "All files (*)"]
            onAccepted: {
                if (!editWin.applyDraft()) return
                var res = ctrl.saveEditedStructure(selectedFile)
                if (res && res.ok) {
                    editWin.panelError = ""
                    editWin.saveIsError = Boolean(res.warning)
                    editWin.saveInfo = "Saved " + res.n_atoms + " atoms (" + res.formula + ") to " + res.path
                        + (res.warning ? (" — " + res.warning) : "")
                } else {
                    editWin.saveIsError = true
                    editWin.saveInfo = (res && res.error) ? res.error : "Failed to save edited structure."
                }
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8

            ScrollView {
                id: editUpperScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: Math.min(editUpperCol.implicitHeight, 140)
                Layout.maximumHeight: Math.min(editUpperCol.implicitHeight, Math.round(editWin.height * 0.56))
                contentWidth: availableWidth
                clip: true

                ColumnLayout {
                    id: editUpperCol
                    width: editUpperScroll.availableWidth
                    spacing: 8

            // Multi-frame guard banner
            Rectangle {
                id: editMultiFrameBanner
                objectName: "editMultiFrameBanner"
                Layout.fillWidth: true
                visible: ctrl.isMultiFrame
                color: win.t.warnSoftBg
                border.color: win.t.warnSoftBorder
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: mfBannerRow.implicitHeight + 12

                RowLayout {
                    id: mfBannerRow
                    anchors.fill: parent
                    anchors.margins: 6
                    spacing: 8

                    Label {
                        Layout.fillWidth: true
                        text: "Structure editing supports single-frame structures only (set Frame in Structure panel). Active edits are paused."
                        font.pixelSize: 11
                        color: win.t.warnSoftText
                        wrapMode: Text.WordWrap
                    }

                    Button {
                        id: editClearAllMultiBtn
                        objectName: "editClearAllMultiBtn"
                        text: "Clear All Ops"
                        font.pixelSize: 11
                        enabled: true
                        onClicked: editWin.commitCandidateOps([], "Cleared all structure operations.")
                    }
                }
            }

            // Stoichiometry HUD + view toggles
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                Rectangle {
                    Layout.fillWidth: true
                    color: ctrl.editClashCount > 0 ? win.t.dangerSoftBg : win.t.subtleBg
                    border.color: ctrl.editClashCount > 0 ? win.t.dangerSoftBorder : win.t.border
                    border.width: win.t.borderWidth
                    radius: 5
                    implicitHeight: editHudLbl.implicitHeight + 10

                    Label {
                        id: editHudLbl
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        verticalAlignment: Text.AlignVCenter
                        text: ctrl.isMultiFrame && ctrl.structureOpCount > 0
                              ? "Multi-frame: edits paused"
                              : (ctrl.editHudText !== "" ? ctrl.editHudText : "No edits applied yet")
                        font.pixelSize: 11
                        font.weight: Font.Medium
                        color: ctrl.editClashCount > 0 ? win.t.dangerSoftText : win.t.textPrimary
                        elide: Text.ElideRight
                    }
                }

                CheckBox {
                    id: editShowDiffChk
                    objectName: "editShowDiffChk"
                    text: "Show Diff"
                    font.pixelSize: 11
                    checked: ctrl.showDiff
                    onToggled: ctrl.showDiff = checked
                }

                CheckBox {
                    id: editPickModeChk
                    objectName: "editPickModeChk"
                    text: "Pick Mode"
                    font.pixelSize: 11
                    checked: ctrl.pickMode
                    onToggled: ctrl.pickMode = checked
                }
            }

            // AI Assistant card
            Rectangle {
                id: editAiCard
                Layout.fillWidth: true
                enabled: !ctrl.isMultiFrame
                color: win.t.subtleBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 6
                implicitHeight: editAiCol.implicitHeight + 16

                ColumnLayout {
                    id: editAiCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 8
                    spacing: 6

                    TextField {
                        id: editAiInput
                        objectName: "editAiInput"
                        Layout.fillWidth: true
                        font.pixelSize: 11
                        enabled: !ctrl.isParsingEditAgent
                        placeholderText: "AI Edit/Select (e.g. select the hydrogen meta to N on the guest ring and replace it with NH2)"
                        onAccepted: editWin.runEditAgent("edit")
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        ComboBox {
                            id: editAgentBackendCombo
                            objectName: "editAgentBackendCombo"
                            Layout.preferredWidth: 128
                            implicitHeight: 26
                            font.pixelSize: 11
                            enabled: !ctrl.isParsingEditAgent
                            model: ctrl.agentBackends
                            currentIndex: Math.max(0, ctrl.agentBackends.indexOf(editWin.dBackend))
                            onActivated: function(idx) {
                                editWin.dBackend = ctrl.agentBackends[idx]
                                ctrl.agentBackend = editWin.dBackend
                            }
                        }

                        Button {
                            id: editApiSettingsBtn
                            objectName: "editApiSettingsBtn"
                            text: editWin.showApiSettings ? "Hide API" : "API..."
                            font.pixelSize: 11
                            implicitHeight: 26
                            onClicked: editWin.showApiSettings = !editWin.showApiSettings
                        }

                        Item { Layout.fillWidth: true }

                        Button {
                            id: editAiSelectBtn
                            objectName: "editAiSelectBtn"
                            text: ctrl.isParsingEditAgent ? "Working..." : "AI Select"
                            font.pixelSize: 11
                            implicitHeight: 26
                            enabled: !ctrl.isParsingEditAgent
                            onClicked: editWin.runEditAgent("select")
                        }

                        Button {
                            id: editAiEditBtn
                            objectName: "editAiEditBtn"
                            text: ctrl.isParsingEditAgent ? "Working..." : "AI Edit"
                            font.pixelSize: 11
                            implicitHeight: 26
                            enabled: !ctrl.isParsingEditAgent
                            onClicked: editWin.runEditAgent("edit")
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        visible: editWin.showApiSettings

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            TextField {
                                id: editApiKeyInput
                                objectName: "editApiKeyInput"
                                Layout.fillWidth: true
                                font.pixelSize: 11
                                echoMode: TextInput.Password
                                placeholderText: "API Key (session only)"
                                onTextChanged: {
                                    if (ctrl.agentApiKey !== text) ctrl.agentApiKey = text
                                }
                            }

                            TextField {
                                id: editModelInput
                                objectName: "editModelInput"
                                Layout.preferredWidth: 150
                                font.pixelSize: 11
                                placeholderText: "Model (optional)"
                                onTextChanged: {
                                    if (ctrl.agentModel !== text) ctrl.agentModel = text
                                }
                            }

                            TextField {
                                id: editBaseUrlInput
                                objectName: "editBaseUrlInput"
                                Layout.preferredWidth: 150
                                font.pixelSize: 11
                                placeholderText: "Base URL (optional)"
                                onTextChanged: {
                                    if (ctrl.agentBaseUrl !== text) ctrl.agentBaseUrl = text
                                }
                            }
                        }

                        Label {
                            Layout.fillWidth: true
                            text: "Session memory only (never saved) — select a provider backend to use an in-memory key."
                            font.pixelSize: 10
                            color: win.t.textMuted
                            wrapMode: Text.WordWrap
                        }
                    }

                    Label {
                        id: editAiInfoLbl
                        objectName: "editAiInfoLbl"
                        Layout.fillWidth: true
                        visible: editWin.aiInfo !== ""
                        text: editWin.aiInfo
                        font.pixelSize: 10
                        color: editWin.aiIsError ? win.t.dangerSoftText : win.t.accentSoftText
                        wrapMode: Text.WordWrap
                    }
                }
            }

            // Selection & quick Delete / Substitute / Replace Group
            Rectangle {
                Layout.fillWidth: true
                enabled: !ctrl.isMultiFrame
                color: win.t.subtleBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 6
                implicitHeight: selCardCol.implicitHeight + 16

                ColumnLayout {
                    id: selCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 8
                    spacing: 6

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            Layout.fillWidth: true
                            text: ctrl.pickedAtomCount > 0
                                  ? ctrl.pickedSummaryText
                                  : "Click atoms in viewport (Shift+Click multi) or select by query:"
                            font.pixelSize: 11
                            color: ctrl.pickedAtomCount > 0 ? win.t.accentSoftText : win.t.textSecondary
                            elide: Text.ElideRight
                        }

                        Button {
                            id: editClearPickBtn
                            objectName: "editClearPickBtn"
                            text: "Clear Pick"
                            font.pixelSize: 10
                            implicitHeight: 24
                            enabled: ctrl.pickedAtomCount > 0
                            onClicked: ctrl.clearPickedAtoms()
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        TextField {
                            id: editQueryInput
                            objectName: "editQueryInput"
                            Layout.fillWidth: true
                            font.pixelSize: 11
                            placeholderText: "Query (e.g. water, metals, index 1-5)"
                            onTextChanged: editWin.queryDirty = true
                        }

                        Button {
                            id: editSelectQueryBtn
                            objectName: "editSelectQueryBtn"
                            text: "Select"
                            font.pixelSize: 11
                            implicitHeight: 26
                            onClicked: {
                                var res = ctrl.selectAtomsByQuery(editQueryInput.text)
                                if (!res || !res.ok) {
                                    editWin.panelError = (res && res.error) ? res.error : "Selection failed."
                                } else {
                                    editWin.queryDirty = false
                                    editWin.panelError = ""
                                }
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Button {
                            id: editDeleteBtn
                            objectName: "editDeleteBtn"
                            text: "Delete"
                            font.pixelSize: 11
                            implicitHeight: 26
                            onClicked: editWin.doQuickDelete()
                        }

                        Rectangle {
                            Layout.preferredWidth: win.t.borderWidth
                            Layout.preferredHeight: 20
                            color: win.t.divider
                        }

                        Label {
                            text: "→ Element:"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                        }

                        TextField {
                            id: editSubElemInput
                            objectName: "editSubElemInput"
                            Layout.preferredWidth: 58
                            font.pixelSize: 11
                            placeholderText: "Co"
                        }

                        Button {
                            id: editSubBtn
                            objectName: "editSubBtn"
                            text: "Substitute"
                            font.pixelSize: 11
                            implicitHeight: 26
                            onClicked: editWin.doQuickSubstitute()
                        }

                        Item { Layout.fillWidth: true }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "Group:"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                        }

                        ComboBox {
                            id: editGroupCombo
                            objectName: "editGroupCombo"
                            Layout.preferredWidth: 132
                            implicitHeight: 26
                            font.pixelSize: 11
                            editable: true
                            model: ctrl.builtinFunctionalGroups
                            Component.onCompleted: editText = currentText
                            onActivated: editText = currentText
                        }

                        Label {
                            text: "Dihedral (°):"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                        }

                        TextField {
                            id: editGroupDihedral
                            objectName: "editGroupDihedral"
                            Layout.preferredWidth: 58
                            font.pixelSize: 11
                            text: "0"
                        }

                        Button {
                            id: editReplaceGroupBtn
                            objectName: "editReplaceGroupBtn"
                            text: "Replace Group"
                            font.pixelSize: 11
                            implicitHeight: 26
                            onClicked: editWin.doQuickReplaceGroup()
                        }

                        Item { Layout.fillWidth: true }
                    }
                }
            }

            // Add Atom / Molecule form
            Rectangle {
                Layout.fillWidth: true
                enabled: !ctrl.isMultiFrame
                color: win.t.subtleBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 6
                implicitHeight: addCardCol.implicitHeight + 16

                ColumnLayout {
                    id: addCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 8
                    spacing: 6

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "Add:"
                            font.pixelSize: 11
                            font.weight: Font.Medium
                            color: win.t.textSecondary
                        }

                        ComboBox {
                            id: editAddKindCombo
                            objectName: "editAddKindCombo"
                            Layout.preferredWidth: 145
                            implicitHeight: 26
                            font.pixelSize: 11
                            model: ["Atom", "Molecule (ASE)", "Molecule (File)"]
                        }

                        Label {
                            text: "Coords:"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                        }

                        ComboBox {
                            id: editCoordModeCombo
                            objectName: "editCoordModeCombo"
                            Layout.preferredWidth: 108
                            implicitHeight: 26
                            font.pixelSize: 11
                            model: ["cartesian", "fractional", "relative"]
                        }

                        CheckBox {
                            id: editWrapChk
                            objectName: "editWrapChk"
                            text: "Wrap"
                            font.pixelSize: 11
                            checked: true
                        }

                        Item { Layout.fillWidth: true }
                    }

                    // Target input row
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: editAddKindCombo.currentIndex === 0 ? "Element:" : (editAddKindCombo.currentIndex === 1 ? "Molecule:" : "File:")
                            font.pixelSize: 11
                            color: win.t.textSecondary
                            Layout.preferredWidth: 58
                        }

                        TextField {
                            id: editAddElemInput
                            objectName: "editAddElemInput"
                            Layout.preferredWidth: 80
                            font.pixelSize: 11
                            placeholderText: "e.g. Li"
                            visible: editAddKindCombo.currentIndex === 0
                        }

                        ComboBox {
                            id: editAddMolCombo
                            objectName: "editAddMolCombo"
                            Layout.fillWidth: true
                            implicitHeight: 26
                            font.pixelSize: 11
                            editable: true
                            model: ctrl.builtinMolecules
                            visible: editAddKindCombo.currentIndex === 1
                            Component.onCompleted: editText = currentText
                            onActivated: editText = currentText
                        }

                        TextField {
                            id: editAddFileInput
                            objectName: "editAddFileInput"
                            Layout.fillWidth: true
                            font.pixelSize: 11
                            placeholderText: "Path to .xyz, .cif, .mol, ..."
                            visible: editAddKindCombo.currentIndex === 2
                        }

                        Button {
                            id: editBrowseMolBtn
                            objectName: "editBrowseMolBtn"
                            text: "Browse..."
                            font.pixelSize: 11
                            implicitHeight: 26
                            visible: editAddKindCombo.currentIndex === 2
                            onClicked: browseMolDialog.open()
                        }

                        Item { Layout.fillWidth: true; visible: editAddKindCombo.currentIndex === 0 }
                    }

                    // Position row
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "Pos (X,Y,Z):"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                            Layout.preferredWidth: 66
                        }
                        TextField {
                            id: editPosX
                            objectName: "editPosX"
                            Layout.preferredWidth: 74
                            font.pixelSize: 11
                            text: "0.0"
                        }
                        TextField {
                            id: editPosY
                            objectName: "editPosY"
                            Layout.preferredWidth: 74
                            font.pixelSize: 11
                            text: "0.0"
                        }
                        TextField {
                            id: editPosZ
                            objectName: "editPosZ"
                            Layout.preferredWidth: 74
                            font.pixelSize: 11
                            text: "0.0"
                        }

                        Item { Layout.fillWidth: true }

                        Button {
                            id: editAddBtn
                            objectName: "editAddBtn"
                            text: "Add to Structure"
                            font.pixelSize: 11
                            implicitHeight: 26
                            onClicked: editWin.doAddFromForm()
                        }
                    }

                    // Relative anchor row
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        visible: editCoordModeCombo.currentText === "relative"

                        Label {
                            text: "Anchor:"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                            Layout.preferredWidth: 66
                        }
                        TextField {
                            id: editAnchorQueryInput
                            objectName: "editAnchorQueryInput"
                            Layout.fillWidth: true
                            font.pixelSize: 11
                            placeholderText: "Anchor query (e.g. index 1 or metals)"
                        }
                        Button {
                            id: editUsePickedAnchorBtn
                            objectName: "editUsePickedAnchorBtn"
                            text: "Use Picked"
                            font.pixelSize: 10
                            implicitHeight: 24
                            enabled: ctrl.pickedAtomCount > 0
                            onClicked: editAnchorQueryInput.text = ctrl.pickedIndexQuery
                        }
                    }

                    // Molecule rotation row
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        visible: editAddKindCombo.currentIndex > 0

                        Label {
                            text: "Rot (deg):"
                            font.pixelSize: 11
                            color: win.t.textSecondary
                            Layout.preferredWidth: 66
                        }
                        TextField {
                            id: editRotX
                            objectName: "editRotX"
                            Layout.preferredWidth: 74
                            font.pixelSize: 11
                            text: "0.0"
                        }
                        TextField {
                            id: editRotY
                            objectName: "editRotY"
                            Layout.preferredWidth: 74
                            font.pixelSize: 11
                            text: "0.0"
                        }
                        TextField {
                            id: editRotZ
                            objectName: "editRotZ"
                            Layout.preferredWidth: 74
                            font.pixelSize: 11
                            text: "0.0"
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }

                }
            }

            // Operations list header
            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                Label {
                    text: "Edit Operations (" + editWin.dOps.length + ")"
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    color: win.t.textMuted
                }

                Item { Layout.fillWidth: true }

                Button {
                    id: editClearOpsBtn
                    objectName: "editClearOpsBtn"
                    text: "Clear Ops"
                    font.pixelSize: 11
                    implicitHeight: 24
                    enabled: !ctrl.isMultiFrame && editWin.dOps.length > 0
                    onClicked: editWin.commitCandidateOps([], "Cleared operations.")
                }
            }

            // Vertical edit operation cards
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 130
                color: win.t.windowBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 4

                Label {
                    anchors.centerIn: parent
                    visible: editWin.dOps.length === 0
                    text: "No structure edits yet.\nPick atoms or enter a query above to delete, substitute, or add atoms/molecules."
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 12
                    color: win.t.textMuted
                }

                ScrollView {
                    id: editOpsScroll
                    objectName: "editOpsScroll"
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    visible: editWin.dOps.length > 0

                    ColumnLayout {
                        width: editOpsScroll.availableWidth
                        spacing: 6

                        Repeater {
                            model: editWin.dOps

                            Rectangle {
                                id: opCard
                                property int opIdx: index
                                Layout.fillWidth: true
                                implicitHeight: opCardRow.implicitHeight + 14
                                color: win.t.subtleBg
                                border.color: modelData.enabled ? win.t.border : win.t.divider
                                border.width: win.t.borderWidth
                                radius: 6
                                opacity: modelData.enabled ? 1.0 : 0.65

                                RowLayout {
                                    id: opCardRow
                                    anchors.fill: parent
                                    anchors.leftMargin: 8
                                    anchors.rightMargin: 8
                                    spacing: 6

                                    CheckBox {
                                        checked: Boolean(modelData.enabled)
                                        enabled: !ctrl.isMultiFrame
                                        onToggled: editWin.toggleOpEnabled(opCard.opIdx, checked)
                                    }

                                    Label {
                                        Layout.fillWidth: true
                                        text: String(modelData.summary || modelData.op || "")
                                        font.pixelSize: 11
                                        color: win.t.textPrimary
                                        elide: Text.ElideRight
                                    }

                                    Button {
                                        text: "↑"
                                        implicitWidth: 26
                                        implicitHeight: 24
                                        enabled: !ctrl.isMultiFrame && opCard.opIdx > 0
                                        onClicked: editWin.moveOp(opCard.opIdx, -1)
                                    }

                                    Button {
                                        text: "↓"
                                        implicitWidth: 26
                                        implicitHeight: 24
                                        enabled: !ctrl.isMultiFrame && opCard.opIdx < editWin.dOps.length - 1
                                        onClicked: editWin.moveOp(opCard.opIdx, 1)
                                    }

                                    Button {
                                        text: "×"
                                        implicitWidth: 26
                                        implicitHeight: 24
                                        enabled: !ctrl.isMultiFrame
                                        onClicked: editWin.removeOpAt(opCard.opIdx)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Save edited structure row
            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Button {
                    id: saveStructureBtn
                    objectName: "saveStructureBtn"
                    text: "Save Structure As..."
                    font.pixelSize: 11
                    implicitHeight: 28
                    enabled: !ctrl.isMultiFrame
                    onClicked: saveStructureDialog.open()
                }

                Label {
                    Layout.fillWidth: true
                    text: editWin.saveInfo
                    font.pixelSize: 11
                    color: editWin.saveIsError ? win.t.warnSoftText : win.t.textSecondary
                    wrapMode: Text.WordWrap
                    elide: Text.ElideRight
                }
            }

            PopupFooter {
                id: editPopupFooter
                objectName: "editPopupFooter"
                errorText: editWin.panelError
                onCancelClicked: editWin.cancelAndClose()
                onApplyClicked: editWin.applyDraft()
                onOkClicked: editWin.okAndClose()
            }
        }
    }

    Window {
        id: logWin
        objectName: "logWin"
        transientParent: win
        title: "Render Log — render_atoms"
        width: 640
        height: 340
        minimumWidth: 420
        minimumHeight: 220
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            visible = false
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                Layout.leftMargin: 12
                Layout.rightMargin: 8

                Label {
                    text: "Log"
                    font.pixelSize: 12
                    font.weight: Font.DemiBold
                    color: win.t.textSecondary
                    Layout.fillWidth: true
                }
                ToolButton {
                    text: "Clear"
                    font.pixelSize: 11
                    onClicked: ctrl.clearLog()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                height: win.t.borderWidth
                color: win.t.divider
            }

            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true

                TextArea {
                    id: logArea
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextArea.WrapAnywhere
                    font.family: "monospace"
                    font.pixelSize: 11
                    color: win.t.textPrimary
                    background: Rectangle { color: win.t.windowBg }
                    text: ctrl.logText
                    onTextChanged: cursorPosition = length
                }
            }

            Rectangle {
                Layout.fillWidth: true
                height: win.t.borderWidth
                color: win.t.divider
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: 8

                Item { Layout.fillWidth: true }
                Button {
                    text: "Close"
                    implicitWidth: 78
                    implicitHeight: 28
                    onClicked: logWin.visible = false
                }
            }
        }
    }

    // ============================================================
    // MAIN WINDOW: Toolbar + full-bleed preview + bottom CLI bar
    // ============================================================
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Compact top toolbar
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 44
            color: win.t.surfaceBg

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 8
                anchors.rightMargin: 8
                spacing: 3

                ToolMenuButton {
                    text: "Structure"
                    active: structureWin.visible
                    onClicked: win.toggleToolWindow(structureWin)
                }
                ToolMenuButton {
                    text: "Style"
                    active: styleWin.visible
                    onClicked: win.toggleToolWindow(styleWin)
                }
                ToolMenuButton {
                    text: "Camera"
                    active: cameraWin.visible
                    onClicked: win.toggleToolWindow(cameraWin)
                }
                ToolMenuButton {
                    text: "Lights"
                    active: lightsWin.visible
                    onClicked: win.toggleToolWindow(lightsWin)
                }
                ToolMenuButton {
                    objectName: "selectBtn"
                    text: ctrl.selectionCount > 0 ? ("Select (" + ctrl.selectionCount + ")") : "Select"
                    active: selectionsWin.visible
                    onClicked: win.toggleToolWindow(selectionsWin)
                }
                ToolMenuButton {
                    objectName: "recipeBtn"
                    text: ctrl.recipeStepCount > 0 ? ("Recipe (" + ctrl.recipeStepCount + ")") : "Recipe"
                    active: recipeWin.visible
                    onClicked: win.toggleToolWindow(recipeWin)
                }
                ToolMenuButton {
                    objectName: "editBtn"
                    text: ctrl.structureOpCount > 0 ? ("Edit (" + ctrl.structureOpCount + ")") : "Edit"
                    active: editWin.visible
                    onClicked: win.toggleToolWindow(editWin)
                }

                ComboBox {
                    id: scenePresetCombo
                    objectName: "scenePresetCombo"
                    Layout.preferredWidth: 116
                    implicitHeight: 28
                    font.pixelSize: 11
                    model: ctrl.scenePresets
                    currentIndex: Math.max(0, ctrl.scenePresets.indexOf(ctrl.activePreset))
                    displayText: ctrl.activePreset !== "" ? ("Scene: " + ctrl.activePreset) : "Scene: custom"
                    onActivated: function(idx) { ctrl.applyScenePreset(ctrl.scenePresets[idx]) }
                    Binding {
                        target: scenePresetCombo
                        property: "currentIndex"
                        value: ctrl.scenePresets.indexOf(ctrl.activePreset)
                        when: ctrl.activePreset !== ""
                    }
                }

                Rectangle {
                    Layout.preferredWidth: win.t.borderWidth
                    Layout.preferredHeight: 22
                    color: win.t.divider
                }

                // Compact Live | Blender toggle
                Rectangle {
                    color: win.t.subtleBg
                    radius: 6
                    border.color: win.t.border
                    border.width: win.t.borderWidth
                    implicitHeight: 28
                    implicitWidth: toggleRow.implicitWidth + 4

                    RowLayout {
                        id: toggleRow
                        anchors.centerIn: parent
                        spacing: 2

                        Rectangle {
                            implicitHeight: 22
                            implicitWidth: liveLbl.implicitWidth + 10
                            radius: 4
                            opacity: ctrl.vtkAvailable ? 1.0 : 0.45
                            color: ctrl.previewMode === "live" ? win.t.accent : "transparent"

                            Label {
                                id: liveLbl
                                anchors.centerIn: parent
                                text: "Live"
                                font.pixelSize: 11
                                font.weight: Font.Medium
                                color: ctrl.previewMode === "live" ? win.t.onAccent : win.t.textSecondary
                            }
                            MouseArea {
                                anchors.fill: parent
                                enabled: ctrl.vtkAvailable
                                cursorShape: Qt.PointingHandCursor
                                onClicked: ctrl.previewMode = "live"
                            }
                        }

                        Rectangle {
                            implicitHeight: 22
                            implicitWidth: blenderLbl.implicitWidth + 10
                            radius: 4
                            color: ctrl.previewMode === "blender" ? win.t.accent : "transparent"

                            Label {
                                id: blenderLbl
                                anchors.centerIn: parent
                                text: "Blender"
                                font.pixelSize: 11
                                font.weight: Font.Medium
                                color: ctrl.previewMode === "blender" ? win.t.onAccent : win.t.textSecondary
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: ctrl.previewMode = "blender"
                            }
                        }
                    }
                }

                // Quick VTK preview overlay pills (Mat | Lights | Light Pos | Axes)
                RowLayout {
                    spacing: 3
                    visible: ctrl.previewMode === "live" && ctrl.vtkAvailable

                    Rectangle {
                        implicitHeight: 24
                        implicitWidth: matPillLbl.implicitWidth + 10
                        radius: 4
                        color: ctrl.reflectMaterials ? win.t.accentSoftBg : win.t.subtleBg
                        border.color: ctrl.reflectMaterials ? win.t.accentSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: matPillLbl
                            anchors.centerIn: parent
                            text: "Mat"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.reflectMaterials ? win.t.accentSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.reflectMaterials = !ctrl.reflectMaterials
                        }
                    }

                    Rectangle {
                        implicitHeight: 24
                        implicitWidth: ltPillLbl.implicitWidth + 10
                        radius: 4
                        color: ctrl.reflectLights ? win.t.accentSoftBg : win.t.subtleBg
                        border.color: ctrl.reflectLights ? win.t.accentSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: ltPillLbl
                            anchors.centerIn: parent
                            text: "Lights"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.reflectLights ? win.t.accentSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.reflectLights = !ctrl.reflectLights
                        }
                    }

                    Rectangle {
                        implicitHeight: 24
                        implicitWidth: posPillLbl.implicitWidth + 10
                        radius: 4
                        color: ctrl.showLights ? win.t.warnSoftBg : win.t.subtleBg
                        border.color: ctrl.showLights ? win.t.warnSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: posPillLbl
                            anchors.centerIn: parent
                            text: "Light Pos"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.showLights ? win.t.warnSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.showLights = !ctrl.showLights
                        }
                    }

                    Rectangle {
                        objectName: "axesPill"
                        implicitHeight: 24
                        implicitWidth: axesPillLbl.implicitWidth + 10
                        radius: 4
                        color: ctrl.showAxes ? win.t.accentSoftBg : win.t.subtleBg
                        border.color: ctrl.showAxes ? win.t.accentSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: axesPillLbl
                            anchors.centerIn: parent
                            text: "Axes"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.showAxes ? win.t.accentSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.showAxes = !ctrl.showAxes
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                Button {
                    text: "Load"
                    Layout.preferredWidth: 44
                    implicitHeight: 28
                    font.pixelSize: 11
                    onClicked: loadCfgDialog.open()
                }
                Button {
                    text: "Save"
                    Layout.preferredWidth: 44
                    implicitHeight: 28
                    font.pixelSize: 11
                    onClicked: saveCfgDialog.open()
                }
                Button {
                    text: "Reset"
                    Layout.preferredWidth: 48
                    implicitHeight: 28
                    font.pixelSize: 11
                    onClicked: ctrl.resetDefaults()
                }
                Button {
                    id: renderBtn
                    objectName: "renderBtn"
                    text: ctrl.isRendering ? "Cancel" : "Render"
                    Layout.preferredWidth: 72
                    Layout.preferredHeight: 30
                    contentItem: Text {
                        text: renderBtn.text
                        color: ctrl.isRendering ? win.t.onDanger : win.t.onAccent
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 6
                        color: ctrl.isRendering
                               ? (renderBtn.down ? win.t.dangerPressed : (renderBtn.hovered ? win.t.dangerHover : win.t.danger))
                               : (renderBtn.down ? win.t.accentPressed : (renderBtn.hovered ? win.t.accentHover : win.t.accent))
                        border.color: ctrl.isRendering ? win.t.dangerPressed : win.t.accentPressed
                        border.width: win.t.borderWidth > 1 ? 2 : 0
                    }
                    onClicked: ctrl.isRendering ? ctrl.cancelRender() : ctrl.startRender()
                }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: win.t.borderWidth
                color: win.t.divider
            }
        }

        // Slim conditional error banner (0px when empty)
        Rectangle {
            Layout.fillWidth: true
            visible: ctrl.errorText !== ""
            color: win.t.dangerSoftBg
            implicitHeight: visible ? Math.max(28, errLbl.implicitHeight + 8) : 0

            Label {
                id: errLbl
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                verticalAlignment: Text.AlignVCenter
                text: ctrl.errorText
                color: win.t.dangerSoftText
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: win.t.borderWidth
                color: win.t.dangerSoftBorder
            }
        }

        // Full-bleed Preview Viewport
        Item {
            id: viewportItem
            objectName: "viewportItem"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            Component.onCompleted: ctrl.setViewportSize(Math.round(width), Math.round(height))
            onWidthChanged: ctrl.setViewportSize(Math.round(width), Math.round(height))
            onHeightChanged: ctrl.setViewportSize(Math.round(width), Math.round(height))

            // Live VTK interactive preview
            Image {
                id: liveImg
                objectName: "liveImg"
                anchors.fill: parent
                source: ctrl.livePreviewSource
                fillMode: Image.PreserveAspectFit
                cache: false
                asynchronous: false
                smooth: true
                visible: ctrl.previewMode === "live" && ctrl.livePreviewSource !== ""
            }

            // Blender rendered preview
            Image {
                id: previewImg
                anchors.fill: parent
                anchors.margins: 4
                source: ctrl.previewSource
                fillMode: Image.PreserveAspectFit
                cache: false
                asynchronous: true
                visible: ctrl.previewMode === "blender" && ctrl.previewSource !== ""
            }

            MouseArea {
                id: liveDragArea
                anchors.fill: parent
                visible: ctrl.previewMode === "live" && ctrl.vtkAvailable
                cursorShape: pressed ? Qt.ClosedHandCursor : ((editWin.visible || ctrl.pickMode) ? Qt.CrossCursor : Qt.OpenHandCursor)
                property real pressX: 0
                property real pressY: 0
                property real lastX: 0
                property real lastY: 0
                property bool dragging: false
                onPressed: function(mouse) {
                    pressX = mouse.x
                    pressY = mouse.y
                    lastX = mouse.x
                    lastY = mouse.y
                    dragging = false
                }
                onPositionChanged: function(mouse) {
                    if (!pressed) return
                    if (!dragging && (editWin.visible || ctrl.pickMode)) {
                        if (Math.hypot(mouse.x - pressX, mouse.y - pressY) < 4.0) return
                    }
                    dragging = true
                    var dx = mouse.x - lastX
                    var dy = mouse.y - lastY
                    lastX = mouse.x
                    lastY = mouse.y
                    if ((mouse.modifiers & Qt.AltModifier) !== 0) {
                        ctrl.dragLights(dx, dy)
                    } else {
                        var roll = (mouse.modifiers & Qt.ShiftModifier) !== 0
                        ctrl.dragRotate(dx, dy, roll)
                    }
                }
                onReleased: function(mouse) {
                    if ((editWin.visible || ctrl.pickMode) && !dragging) {
                        ctrl.pickAtomAt(mouse.x, mouse.y, liveImg.width, liveImg.height, (mouse.modifiers & Qt.ShiftModifier) !== 0)
                    }
                    dragging = false
                }
                onCanceled: dragging = false
                onDoubleClicked: {
                    if (editWin.visible || ctrl.pickMode) return
                    ctrl.applyRotationPreset(0, 0, 0)
                }
                onWheel: function(wheel) {
                    var dy = wheel.angleDelta.y
                    if (dy !== 0) {
                        ctrl.zoomBy(dy > 0 ? 1.12 : 1.0 / 1.12)
                    }
                }
            }

            // Top-left floating structure diff / pick HUD pill
            Rectangle {
                id: editHudPill
                objectName: "editHudPill"
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.margins: 10
                visible: ctrl.previewMode === "live" && (ctrl.structureOpCount > 0 || ctrl.pickedAtomCount > 0)
                color: ctrl.editClashCount > 0 ? win.t.dangerSoftBg : win.t.pillBg
                border.color: ctrl.editClashCount > 0 ? win.t.dangerSoftBorder : win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: editHudRow.implicitHeight + 6
                implicitWidth: Math.min(viewportItem.width * 0.65, editHudRow.implicitWidth + 14)

                RowLayout {
                    id: editHudRow
                    anchors.centerIn: parent
                    spacing: 8

                    Label {
                        Layout.maximumWidth: Math.max(120, viewportItem.width * 0.5)
                        text: ctrl.isMultiFrame && ctrl.structureOpCount > 0
                              ? "Multi-frame: edits paused"
                              : (ctrl.editHudText !== "" ? ctrl.editHudText : ctrl.pickedSummaryText)
                        font.pixelSize: 10
                        font.weight: Font.Medium
                        color: ctrl.editClashCount > 0 ? win.t.dangerSoftText : win.t.textSecondary
                        elide: Text.ElideRight
                    }

                    CheckBox {
                        id: diffToggleChk
                        objectName: "diffToggleChk"
                        text: "Diff"
                        font.pixelSize: 10
                        padding: 0
                        spacing: 3
                        checked: ctrl.showDiff
                        onToggled: ctrl.showDiff = checked
                    }
                }
            }

            // Top-right floating summary pill
            Rectangle {
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 10
                color: win.t.pillBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: summaryPillLbl.implicitHeight + 8
                implicitWidth: summaryPillLbl.implicitWidth + 14

                Label {
                    id: summaryPillLbl
                    anchors.centerIn: parent
                    text: ctrl.representation + " · " + ctrl.projection + " · " + ctrl.colorScheme + " · " + ctrl.material + " · " + ctrl.lightPreset
                          + (ctrl.statusText !== "Ready" ? " · " + ctrl.statusText : "")
                    font.pixelSize: 10
                    color: ctrl.isRendering ? win.t.accentSoftText : win.t.textSecondary
                }
            }

            // Bottom-left floating info pill
            Rectangle {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                anchors.margins: 10
                visible: ctrl.previewMode === "live" && ctrl.liveInfoText !== ""
                color: win.t.pillBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: livePillLbl.implicitHeight + 8
                implicitWidth: livePillLbl.implicitWidth + 14

                Label {
                    id: livePillLbl
                    anchors.centerIn: parent
                    text: ctrl.liveInfoText + "  ·  Rot (" + ctrl.rx.toFixed(0) + "°, " + ctrl.ry.toFixed(0) + "°, " + ctrl.rz.toFixed(0) + "°)  ·  Drag: rotate · Shift: roll · Alt: lights · Scroll: zoom"
                    font.pixelSize: 10
                    color: win.t.textSecondary
                }
            }

            // Bottom-right compact zoom control pill
            Rectangle {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 10
                visible: ctrl.previewMode === "live" && ctrl.vtkAvailable
                color: win.t.pillStrongBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: 24
                implicitWidth: zoomPillRow.implicitWidth + 6

                RowLayout {
                    id: zoomPillRow
                    anchors.centerIn: parent
                    spacing: 2

                    Rectangle {
                        implicitWidth: 22; implicitHeight: 20; radius: 3
                        color: zOutMa.pressed ? win.t.pressedBg : (zOutMa.containsMouse ? win.t.hoverBg : "transparent")
                        Label { anchors.centerIn: parent; text: "−"; font.pixelSize: 13; font.weight: Font.Bold; color: win.t.textPrimary }
                        MouseArea {
                            id: zOutMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.zoomBy(1.0 / 1.2)
                        }
                    }
                    Rectangle {
                        implicitWidth: zPctLbl.implicitWidth + 10; implicitHeight: 20; radius: 3
                        color: zRstMa.pressed ? win.t.pressedBg : (zRstMa.containsMouse ? win.t.hoverBg : "transparent")
                        Label {
                            id: zPctLbl; anchors.centerIn: parent
                            text: Math.round(ctrl.zoom * 100) + "%"
                            font.family: "monospace"; font.pixelSize: 10; color: win.t.textPrimary
                        }
                        MouseArea {
                            id: zRstMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.resetZoom()
                        }
                    }
                    Rectangle {
                        implicitWidth: 22; implicitHeight: 20; radius: 3
                        color: zInMa.pressed ? win.t.pressedBg : (zInMa.containsMouse ? win.t.hoverBg : "transparent")
                        Label { anchors.centerIn: parent; text: "+"; font.pixelSize: 13; font.weight: Font.Bold; color: win.t.textPrimary }
                        MouseArea {
                            id: zInMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.zoomBy(1.2)
                        }
                    }
                }
            }

            // Empty-state placeholder
            ColumnLayout {
                anchors.centerIn: parent
                spacing: 6
                visible: ((ctrl.previewMode === "blender" && ctrl.previewSource === "")
                          || (ctrl.previewMode === "live" && ctrl.livePreviewSource === ""))
                         && !ctrl.isRendering

                Label {
                    text: ctrl.previewMode === "live"
                          ? (ctrl.inputFile !== "" ? "Loading live preview…" : "No live preview yet")
                          : "No Blender render yet"
                    font.pixelSize: 15
                    font.weight: Font.DemiBold
                    color: win.t.textSecondary
                    Layout.alignment: Qt.AlignHCenter
                }
                Label {
                    text: ctrl.previewMode === "live"
                          ? (ctrl.inputFile !== ""
                             ? "Preparing structure geometry and shaders in the background."
                             : "Open Structure to select a valid structure file for VTK preview.")
                          : "Adjust options in the toolbar windows and click Render."
                    font.pixelSize: 12
                    color: win.t.textMuted
                    Layout.alignment: Qt.AlignHCenter
                }
            }

            // Rendering overlay
            Rectangle {
                anchors.fill: parent
                color: win.t.busyBackdrop
                visible: ctrl.isRendering

                ColumnLayout {
                    anchors.centerIn: parent
                    spacing: 10

                    BusyIndicator {
                        running: ctrl.isRendering
                        Layout.alignment: Qt.AlignHCenter
                    }
                    Label {
                        text: ctrl.statusText
                        font.pixelSize: 13
                        font.weight: Font.Medium
                        color: win.t.textPrimary
                        Layout.alignment: Qt.AlignHCenter
                    }
                }
            }
        }

        // Multi-frame trajectory playback bar (only visible when >1 frame in Live VTK mode)
        Rectangle {
            Layout.fillWidth: true
            height: win.t.borderWidth
            color: win.t.divider
            visible: ctrl.previewMode === "live" && ctrl.frameCount > 1
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            color: win.t.surfaceBg
            visible: ctrl.previewMode === "live" && ctrl.frameCount > 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 6

                Button {
                    text: "|<"
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 28
                    font.family: "monospace"
                    font.pixelSize: 11
                    onClicked: ctrl.firstFrame()
                }
                Button {
                    text: "<"
                    Layout.preferredWidth: 30
                    Layout.preferredHeight: 28
                    font.family: "monospace"
                    font.pixelSize: 12
                    onClicked: ctrl.stepFrame(-1)
                }
                Button {
                    id: playBtn
                    text: ctrl.isPlaying ? "Pause" : "Play"
                    Layout.preferredWidth: 64
                    Layout.preferredHeight: 28
                    contentItem: Text {
                        text: playBtn.text
                        color: ctrl.isPlaying ? win.t.onWarn : win.t.onAccent
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 5
                        color: ctrl.isPlaying
                               ? (playBtn.down ? win.t.warnPressed : (playBtn.hovered ? win.t.warnHover : win.t.warn))
                               : (playBtn.down ? win.t.accentPressed : (playBtn.hovered ? win.t.accentHover : win.t.accent))
                        border.color: ctrl.isPlaying ? win.t.warnPressed : win.t.accentPressed
                        border.width: win.t.borderWidth > 1 ? 2 : 0
                    }
                    onClicked: ctrl.togglePlay()
                }
                Button {
                    text: ">"
                    Layout.preferredWidth: 30
                    Layout.preferredHeight: 28
                    font.family: "monospace"
                    font.pixelSize: 12
                    onClicked: ctrl.stepFrame(1)
                }
                Button {
                    text: ">|"
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 28
                    font.family: "monospace"
                    font.pixelSize: 11
                    onClicked: ctrl.lastFrame()
                }
                Slider {
                    id: frameSlider
                    Layout.fillWidth: true
                    from: 0
                    to: Math.max(1, ctrl.frameCount - 1)
                    stepSize: 1
                    value: ctrl.currentFrame
                    onMoved: ctrl.seekFrame(Math.round(value))
                    Binding { target: frameSlider; property: "value"; value: ctrl.currentFrame; when: !frameSlider.pressed }
                }
                Label {
                    text: (ctrl.currentFrame + 1) + " / " + ctrl.frameCount
                    font.family: "monospace"
                    font.pixelSize: 11
                    color: win.t.textSecondary
                    Layout.preferredWidth: 54
                    horizontalAlignment: Text.AlignRight
                }
                CheckBox {
                    text: "Loop"
                    font.pixelSize: 11
                    checked: ctrl.loopPlayback
                    onToggled: ctrl.loopPlayback = checked
                }
            }
        }

        // Docked CLI command bar (with Theme selector, Copy, and Log popup button)
        Rectangle {
            objectName: "cliBar"
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            color: win.t.surfaceBg

            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: win.t.borderWidth
                color: win.t.divider
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 10
                spacing: 6

                Label {
                    text: "CLI"
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    color: win.t.textMuted
                }
                TextField {
                    Layout.fillWidth: true
                    text: ctrl.cliCommand
                    readOnly: true
                    selectByMouse: true
                    font.family: "monospace"
                    font.pixelSize: 11
                }
                ComboBox {
                    id: uiThemeCombo
                    objectName: "uiThemeCombo"
                    Layout.preferredWidth: 185
                    implicitHeight: 26
                    font.pixelSize: 11
                    model: ctrl.uiThemeLabels
                    currentIndex: Math.max(0, ctrl.uiThemeNames.indexOf(ctrl.uiTheme))
                    onActivated: function(idx) { ctrl.uiTheme = ctrl.uiThemeNames[idx] }
                    Binding {
                        target: uiThemeCombo
                        property: "currentIndex"
                        value: Math.max(0, ctrl.uiThemeNames.indexOf(ctrl.uiTheme))
                    }
                }
                Button {
                    text: "Copy"
                    implicitHeight: 26
                    font.pixelSize: 11
                    onClicked: ctrl.copyCliCommand()
                }
                Rectangle {
                    id: logBtn
                    objectName: "logBtn"
                    implicitHeight: 26
                    implicitWidth: logBtnRow.implicitWidth + 16
                    radius: 5
                    color: logWin.visible
                           ? (logBtnMa.pressed ? win.t.accentPressed : (logBtnMa.containsMouse ? win.t.accentHover : win.t.accent))
                           : (logBtnMa.pressed ? win.t.pressedBg : (logBtnMa.containsMouse ? win.t.hoverBg : win.t.subtleBg))
                    border.color: logWin.visible ? win.t.accentPressed : win.t.border
                    border.width: win.t.borderWidth

                    RowLayout {
                        id: logBtnRow
                        anchors.centerIn: parent
                        spacing: 5

                        Label {
                            text: "Log"
                            font.pixelSize: 11
                            font.weight: Font.Medium
                            color: logWin.visible ? win.t.onAccent : win.t.textPrimary
                        }
                        Rectangle {
                            visible: ctrl.errorText !== ""
                            width: 6
                            height: 6
                            radius: 3
                            color: logWin.visible ? win.t.onAccent : win.t.danger
                        }
                    }

                    MouseArea {
                        id: logBtnMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: win.toggleLogWindow()
                    }
                }
            }
        }
    }
}
