# OpenFocus UI audit (generated)

Source root: `OpenFocus` — 692 Python files scanned with AST (read-only).
Regenerate: `python tools/audit_openfocus.py <OpenFocus checkout>`

## QtWidgets usage by priority

| Class | Priority | Count | First sites |
| --- | --- | --- | --- |
| `QWidget` | base | 407 | controllers/label_manager.py:23, controllers/label_manager.py:148, controllers/label_manager.py:817 |
| `QLabel` | P0 | 372 | controllers/client_governance.py:9, controllers/client_governance.py:321, controllers/label_manager.py:23 |
| `QDialog` | P0 | 104 | controllers/client_governance.py:9, controllers/client_governance.py:316, controllers/label_manager.py:23 |
| `QPushButton` | P0 | 100 | controllers/client_governance.py:9, controllers/client_governance.py:37, controllers/gallery_controller.py:20 |
| `QComboBox` | P0 | 97 | controllers/label_manager.py:23, controllers/label_manager.py:823, controllers/label_manager.py:830 |
| `QMessageBox` | P0 | 91 | controllers/_manager_common.py:39, controllers/batch_manager.py:9, controllers/batch_manager.py:343 |
| `QLineEdit` | P0 | 89 | controllers/label_manager.py:23, controllers/label_manager.py:839, controllers/label_manager.py:915 |
| `QListWidget` | P0 | 85 | controllers/label_manager.py:23, controllers/label_manager.py:799, dialogs/account_center.py:16 |
| `QCheckBox` | P0 | 79 | controllers/_manager_common.py:47, controllers/label_manager.py:23, controllers/label_manager.py:846 |
| `QScrollArea` | P0 | 70 | controllers/label_manager.py:23, controllers/label_manager.py:141, dialogs/_community_layout.py:8 |
| `QSlider` | P0 | 66 | dialogs/batch.py:11, dialogs/batch.py:124, dialogs/compare.py:8 |
| `QFrame` | P1 | 48 | controllers/label_manager.py:23, controllers/label_manager.py:938, dialogs/_community_layout.py:8 |
| `QMainWindow` | P0 | 48 | main.py:205, tests/test_activity_logging.py:23, tests/test_activity_logging.py:32 |
| `QSpinBox` | P0 | 46 | controllers/label_manager.py:23, controllers/label_manager.py:948, dialogs/batch.py:11 |
| `QProgressBar` | P0 | 40 | controllers/render_manager.py:11, controllers/render_manager.py:2409, controllers/source_manager.py:11 |
| `QDialogButtonBox` | P0 | 38 | controllers/client_governance.py:9, controllers/client_governance.py:324, controllers/label_manager.py:23 |
| `QMenu` | P0 | 35 | controllers/gallery_controller.py:20, controllers/gallery_controller.py:632, controllers/output_manager.py:20 |
| `QSplitter` | P0 | 31 | dialogs/batch.py:11, dialogs/compare.py:8, dialogs/compare.py:371 |
| `QRadioButton` | P0 | 29 | dialogs/batch.py:11, dialogs/batch.py:1486, dialogs/batch.py:1489 |
| `QTabWidget` | P0 | 24 | dialogs/account_center.py:16, dialogs/account_center.py:596, dialogs/advanced_settings.py:10 |
| `QGroupBox` | P0 | 19 | controllers/label_manager.py:23, controllers/label_manager.py:130, dialogs/depthmap.py:17 |
| `QAbstractItemView` | base | 19 | dialogs/batch.py:11, dialogs/mosaic.py:12, dialogs/mosaic_control_points.py:9 |
| `QDoubleSpinBox` | P0 | 16 | dialogs/depthmap.py:17, dialogs/depthmap.py:1011, dialogs/mosaic.py:12 |
| `QToolButton` | P0 | 15 | controllers/label_manager.py:23, controllers/label_manager.py:885, dialogs/advanced_settings.py:10 |
| `QPlainTextEdit` | P1 | 15 | controllers/source_manager.py:11, dialogs/feedback.py:7, dialogs/feedback.py:96 |
| `QFileDialog` | P1 | 12 | core/control/server.py:21, tests/test_batch_drag_drop.py:959, tests/test_control_channel.py:22 |
| `QProgressDialog` | P0 | 11 | controllers/export_manager.py:12, controllers/export_manager.py:343, controllers/output_manager.py:20 |
| `QStackedWidget` | P1 | 11 | dialogs/account_center.py:16, dialogs/account_center.py:236, dialogs/compare.py:8 |
| `QFontComboBox` | P2 | 8 | controllers/label_manager.py:23, controllers/label_manager.py:869, dialogs/scalebar.py:10 |
| `QToolTip` | P0 | 8 | controllers/source_hover.py:8, dialogs/compare.py:8, dialogs/retouch.py:28 |
| `QAbstractSpinBox` | base | 8 | controllers/source_manager.py:11, core/app.py:10, dialogs/live_preview.py:20 |
| `QTextEdit` | P1 | 8 | controllers/source_manager.py:11, dialogs/about.py:13, dialogs/about.py:63 |
| `QColorDialog` | P1 | 6 | controllers/label_manager.py:23, core/control/color_dialogs.py:7, core/control/server.py:21 |
| `QAbstractButton` | base | 5 | dialogs/advanced_settings_filter.py:4, tests/test_account_center_dialog.py:15, ui/activity.py:8 |
| `QTableWidget` | P1 | 5 | dialogs/mosaic_control_points.py:9, dialogs/mosaic_control_points.py:225, dialogs/watch_folder.py:11 |
| `QInputDialog` | P2 | 3 | controllers/export_manager.py:12, tests/test_sharpness_previews.py:13, widgets/sharpness_curve.py:12 |
| `QStatusBar` | P0 | 3 | tests/test_menu_translations.py:214, tests/test_menu_translations.py:224, ui/status_bar.py:11 |
| `QTreeWidget` | P1 | 2 | dialogs/batch.py:11, dialogs/batch.py:327 |
| `QGraphicsView` | base | 2 | dialogs/mosaic.py:12, dialogs/mosaic_control_points.py:9 |
| `QTableView` | P1 | 2 | dialogs/mosaic_scan.py:3, dialogs/mosaic_scan.py:75 |
| `QAbstractScrollArea` | base | 2 | dialogs/stack_video_export.py:9, ui/control_surface.py:5 |
| `QTreeView` | P1 | 2 | tests/test_file_dialogs.py:8, utils/file_dialogs.py:12 |
| `QAbstractSlider` | base | 2 | ui/activity.py:8, ui/onboarding_tour.py:10 |
| `QMenuBar` | P0 | 1 | ui/activity.py:8 |
| `QTabBar` | P0 | 1 | ui/activity.py:8 |

## SPEC coverage

- P0 found (26): `QCheckBox`, `QComboBox`, `QDialog`, `QDialogButtonBox`, `QDoubleSpinBox`, `QGroupBox`, `QLabel`, `QLineEdit`, `QListWidget`, `QMainWindow`, `QMenu`, `QMenuBar`, `QMessageBox`, `QProgressBar`, `QProgressDialog`, `QPushButton`, `QRadioButton`, `QScrollArea`, `QSlider`, `QSpinBox`, `QSplitter`, `QStatusBar`, `QTabBar`, `QTabWidget`, `QToolButton`, `QToolTip`
- P0 absent (2): `QScrollBar`, `QToolBar`
- P1 found (10): `QColorDialog`, `QFileDialog`, `QFrame`, `QPlainTextEdit`, `QStackedWidget`, `QTableView`, `QTableWidget`, `QTextEdit`, `QTreeView`, `QTreeWidget`
- P1 absent (1): `QDockWidget`
- P2 found (2): `QFontComboBox`, `QInputDialog`
- Used but unbucketed (needs a migration decision): 

## Custom QWidget subclasses

| Class | Bases | Where |
| --- | --- | --- |
| `AnnouncementBanner` | InlineBanner | controllers/client_governance.py:31 |
| `_StackFolderPicker` | FileDialog | controllers/source_manager.py:92 |
| `_QrLabel` | QLabel | dialogs/_community_layout.py:125 |
| `ContactInfoDialog` | _LicenseDialogMixin, QDialog | dialogs/about.py:258 |
| `LicenseTextDialog` | QDialog | dialogs/about.py:453 |
| `AboutDialog` | _LicenseDialogMixin, QDialog | dialogs/about.py:476 |
| `EnvironmentInfoDialog` | QDialog | dialogs/about.py:49 |
| `AccountDialog` | QDialog | dialogs/account.py:91 |
| `AccountCenterDialog` | QDialog | dialogs/account_center.py:195 |
| `AdvancedSettingsDialog` | QDialog | dialogs/advanced_settings.py:140 |
| `FolderImportDialog` | QDialog | dialogs/batch.py:1468 |
| `BatchProcessingDialog` | QDialog | dialogs/batch.py:176 |
| `BatchConverterDialog` | QDialog | dialogs/batch_converter.py:144 |
| `_ActionFlowPanel` | FlowPanel | dialogs/compare.py:55 |
| `_MethodFlowPanel` | FlowPanel | dialogs/compare.py:65 |
| `CompareDialog` | QDialog | dialogs/compare.py:75 |
| `DepthMeasurementCoordinates` | FlowPanel | dialogs/depth_measurement.py:164 |
| `DepthProfilePlot` | QWidget | dialogs/depth_measurement.py:226 |
| `DepthMeasurementCanvas` | QLabel | dialogs/depth_measurement.py:23 |
| `DepthMapDialog` | QDialog | dialogs/depthmap.py:1038 |
| `_GradientBar` | QLabel | dialogs/depthmap.py:906 |
| `_CustomSchemeDialog` | QDialog | dialogs/depthmap.py:950 |
| `DustMapDialog` | QDialog | dialogs/dustmap.py:129 |
| `FeedbackDialog` | QDialog | dialogs/feedback.py:26 |
| `FontSizeDialog` | QDialog | dialogs/font_size.py:11 |
| `_AuthorAvatarDot` | QLabel | dialogs/gallery_hub.py:1040 |
| `_GalleryBaseDialog` | QDialog | dialogs/gallery_hub.py:1155 |
| `GalleryAgreementDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1214 |
| `ReportContentDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1231 |
| `UploadPromptDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1271 |
| `HonorCardDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1326 |
| `AuthorShowcaseDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1390 |
| `BoostWorkDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1556 |
| `WorkDetailDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:1707 |
| `GalleryHubDialog` | _GalleryBaseDialog | dialogs/gallery_hub.py:2024 |
| `_RoundedCoverButton` | QPushButton | dialogs/gallery_hub.py:948 |
| `RenderMethodHelpDialog` | HelpDialog | dialogs/help.py:100 |
| `RegistrationHelpDialog` | HelpDialog | dialogs/help.py:114 |
| `TileHelpDialog` | HelpDialog | dialogs/help.py:132 |
| `HelpDialog` | QDialog | dialogs/help.py:53 |
| `Html3DExportDialog` | QDialog | dialogs/html_3d_export.py:26 |
| `HtmlAnimationDialog` | QDialog | dialogs/html_animation.py:161 |
| `LivePreviewCanvas` | QWidget | dialogs/live_preview.py:138 |
| `DepthHistogramWidget` | QWidget | dialogs/live_preview.py:413 |
| `SubstackRangeSlider` | QWidget | dialogs/live_preview.py:536 |
| `_ParamSliderRow` | QWidget | dialogs/live_preview.py:663 |
| `LivePreviewDialog` | QDialog | dialogs/live_preview.py:927 |
| `_Canvas` | QGraphicsView | dialogs/mosaic.py:238 |
| `_MosaicList` | QListWidget | dialogs/mosaic.py:251 |
| `MosaicDialog` | QDialog | dialogs/mosaic.py:276 |
| `MosaicControlPointsDialog` | QDialog | dialogs/mosaic_control_points.py:170 |
| `_SourcePreview` | QGraphicsView | dialogs/mosaic_control_points.py:31 |
| `_BrushPreview` | _SourcePreview | dialogs/mosaic_mask.py:19 |
| `MosaicMaskDialog` | QDialog | dialogs/mosaic_mask.py:63 |
| `MosaicSettingsPanel` | QWidget | dialogs/mosaic_panels.py:29 |
| `MosaicScanPreview` | QDialog | dialogs/mosaic_scan.py:64 |
| `RawDevelopDialog` | QDialog | dialogs/raw_develop.py:117 |
| `RenderQueueDialog` | QDialog | dialogs/render_queue.py:253 |
| `_QueueItemCard` | QFrame | dialogs/render_queue.py:87 |
| `_OptionLabel` | QLabel | dialogs/render_settings.py:14 |
| `RenderSettingsDialog` | QDialog | dialogs/render_settings.py:39 |
| `RenderSubstacksDialog` | QDialog | dialogs/render_substacks.py:30 |
| `ReportReviewDialog` | QDialog | dialogs/report_review.py:40 |
| `_CheckpointDialog` | _RetouchProgressDialog | dialogs/retouch.py:1056 |
| `RetouchProjectLoadDialog` | _RetouchProgressDialog | dialogs/retouch.py:1102 |
| `_ToneDialog` | _WorkerDialogMixin, QDialog | dialogs/retouch.py:1113 |
| `_AutoBackgroundDialog` | _WorkerDialogMixin, QDialog | dialogs/retouch.py:1314 |
| `_RetouchCanvas` | QWidget | dialogs/retouch.py:1551 |
| `RetouchDialog` | QDialog | dialogs/retouch.py:1863 |
| `_RetouchProgressDialog` | _WorkerDialogMixin, QDialog | dialogs/retouch.py:412 |
| `StandaloneRetouchLoadDialog` | _RetouchProgressDialog | dialogs/retouch.py:453 |
| `_ColorSwatchWidget` | QWidget | dialogs/retouch.py:522 |
| `_RetouchIconButton` | QPushButton | dialogs/retouch.py:733 |
| `_RetouchNumberSpinBox` | QSpinBox | dialogs/retouch.py:850 |
| `_NumberRow` | QWidget | dialogs/retouch.py:860 |
| `MissingDataExportDialog` | QDialog | dialogs/retouch_export.py:120 |
| `ROIRenderOptionsDialog` | QDialog | dialogs/roi.py:13 |
| `ScaleBarDialog` | QDialog | dialogs/scalebar.py:51 |
| `DurationDialog` | QDialog | dialogs/settings.py:110 |
| `_DownsamplePercentSpinBox` | QSpinBox | dialogs/settings.py:174 |
| `_DownsampleSizeDiagram` | QWidget | dialogs/settings.py:188 |
| `DownsampleDialog` | QDialog | dialogs/settings.py:220 |
| `StackVideoExportDialog` | QDialog | dialogs/stack_video_export.py:102 |
| `AnaglyphExportDialog` | _StereoExportDialog | dialogs/stereo_3d_export.py:178 |
| `StereoPairExportDialog` | _StereoExportDialog | dialogs/stereo_3d_export.py:184 |
| `_DimensionSpinBox` | StepperSpinBox | dialogs/stereo_3d_export.py:190 |
| `TurntableExportDialog` | QDialog | dialogs/stereo_3d_export.py:203 |
| `_StereoExportDialog` | QDialog | dialogs/stereo_3d_export.py:65 |
| `SupportUsDialog` | QDialog | dialogs/support.py:14 |
| `_SetupProgress` | QDialog | dialogs/video_ffmpeg.py:45 |
| `WatchFolderDialog` | QDialog | dialogs/watch_folder.py:53 |
| `WatermarkDialog` | QDialog | dialogs/watermark.py:41 |
| `WelcomeDialog` | QDialog | dialogs/welcome.py:25 |
| `OpenFocus` | QMainWindow | main.py:670 |
| `Host` | QWidget | tests/test_advanced_settings_profile.py:22 |
| `Desktop` | QMainWindow | tests/test_client_governance.py:71 |
| `FakeWindow` | QWidget | tests/test_client_maintainability.py:215 |
| `_PaintedSource` | SourceCanvas | tests/test_compare_canvas.py:14 |
| `_EventProbe` | QWidget | tests/test_control_channel.py:231 |
| `_Stub` | QWidget | tests/test_depth_map.py:221 |
| `_FailingHonorDialog` | QDialog | tests/test_gallery_integration_ctl.py:1202 |
| `Window` | OpenFocus | tests/test_gui_units.py:1556 |
| `Preview` | LabelPreview | tests/test_label_native_preview.py:42 |
| `Window` | QMainWindow | tests/test_menu_translations.py:19 |
| `Window` | QWidget | tests/test_output_list.py:225 |
| `_DummyHost` | QWidget | tests/test_result_canvas_context_menu.py:51 |
| `W` | QWidget | tests/test_retouch.py:871 |
| `ROIWindow` | QWidget | tests/test_roi_deferred_consumers.py:224 |
| `DummyWindow` | QWidget | tests/test_source_list_interaction.py:95 |
| `CountingLabel` | MagnifierLabel | tests/test_stable_canvas_fluency.py:80 |
| `DummyWindow` | QMainWindow | tests/test_stack_video_export.py:853 |
| `FakeWindow` | QWidget | tests/test_swarm_ui_polish.py:528 |
| `_Host` | QWidget | tests/test_updater.py:583 |
| `TrackingList` | QListWidget | tests/test_ux_io_progress_drag.py:394 |
| `_Watcher` | QWidget | tests/test_ux_pipeline_onboarding.py:375 |
| `PaintCountingLabel` | MagnifierLabel | tests/test_view_input_regressions.py:103 |
| `Host` | QWidget | tests/test_watermark_gui.py:711 |
| `_DialogHost` | QWidget | tests/test_watermark_gui.py:86 |
| `Dialog` | QDialog | tests/test_window_geometry.py:219 |
| `Dialog` | QDialog | tests/test_window_geometry.py:264 |
| `Widget` | WipeCompareWidget | tests/test_wipe_compare.py:673 |
| `InlineBanner` | QWidget | ui/accelerator_setup.py:145 |
| `AcceleratorBanner` | InlineBanner | ui/accelerator_setup.py:166 |
| `_PackDialog` | QDialog | ui/accelerator_setup.py:68 |
| `AlgorithmParameterPanel` | QWidget | ui/algorithm_parameters.py:120 |
| `_WholeLevelEditor` | StepperSpinBox | ui/algorithm_parameters.py:40 |
| `IllustratedHelpDialog` | HelpDialog | ui/context_help.py:195 |
| `_HelpTargetOverlay` | QWidget | ui/context_help.py:294 |
| `ContextHelpBeacon` | QPushButton | ui/context_help.py:569 |
| `FusionMaskEditor` | QWidget | ui/fusion_mask_editor.py:29 |
| `ROICoordinatesDialog` | QDialog | ui/image_panels.py:113 |
| `_LiveFusionPreviewPage` | QWidget | ui/image_panels.py:199 |
| `_ResultZoomBar` | QWidget | ui/image_panels.py:288 |
| `_WipeFollowCheckBox` | QCheckBox | ui/image_panels.py:426 |
| `_WipeBar` | QWidget | ui/image_panels.py:454 |
| `_ExposureReferenceBadge` | QLabel | ui/image_panels.py:471 |
| `_SpotlightBackdrop` | QWidget | ui/onboarding_tour.py:119 |
| `_CoachCard` | QFrame | ui/onboarding_tour.py:198 |
| `ElidingButton` | _ElidingTextMixin, QPushButton | ui/right_panel.py:131 |
| `ElidingLabel` | _ElidingTextMixin, QLabel | ui/right_panel.py:234 |
| `_DeviceStatusLabel` | ElidingLabel | ui/right_panel.py:283 |
| `_ConfigurationContents` | QWidget | ui/right_panel.py:288 |
| `IconActionButton` | ElidingButton | ui/right_panel.py:298 |
| `_MethodHelpButton` | QPushButton | ui/right_panel.py:403 |
| `_WorkspaceParameterPanel` | AlgorithmParameterPanel | ui/right_panel.py:424 |
| `ElidingCheckBox` | QCheckBox | ui/right_panel.py:82 |
| `SensorCleanupControls` | QWidget | ui/sensor_cleanup.py:51 |
| `WorkspaceStatusBar` | QStatusBar | ui/status_bar.py:168 |
| `SponsorLink` | QLabel | ui/status_bar.py:21 |
| `FileDialog` | QFileDialog | utils/file_dialogs.py:443 |
| `_PixelProgress` | QProgressDialog | utils/frame_pixels.py:217 |
| `_DirectoryPathEdit` | QLineEdit | utils/ui_utils.py:48 |
| `_Canvas` | QWidget | widgets/compare_canvas.py:15 |
| `DetailCanvas` | _Canvas | widgets/compare_canvas.py:339 |
| `SourceCanvas` | _Canvas | widgets/compare_canvas.py:51 |
| `DanmakuActionPopover` | QFrame | widgets/danmaku_overlay.py:293 |
| `DanmakuComposerBar` | QFrame | widgets/danmaku_overlay.py:468 |
| `DanmakuOverlay` | QWidget | widgets/danmaku_overlay.py:660 |
| `DepthSurface` | QWidget | widgets/depth_surface.py:23 |
| `ExifMacroChipBar` | QWidget | widgets/exif_macro_bar.py:51 |
| `FlowPanel` | QWidget | widgets/flow_layout.py:66 |
| `GalleryScreensaverWindow` | QWidget | widgets/gallery_screensaver.py:16 |
| `GalleryShowcaseWindow` | QWidget | widgets/gallery_showcase.py:1150 |
| `CommentReplyDrawer` | QFrame | widgets/gallery_showcase.py:244 |
| `GalleryShowcaseWidget` | QWidget | widgets/gallery_showcase.py:469 |
| `LabelPreview` | QLabel | widgets/label_preview.py:42 |
| `MagnifierLabel` | QLabel | widgets/magnifier_label.py:54 |
| `OutputListWidget` | QListWidget | widgets/output_list.py:18 |
| `PreviewFrameSlider` | QSlider | widgets/preview_frame_slider.py:8 |
| `SharpnessCurveWidget` | QWidget | widgets/sharpness_curve.py:24 |
| `SourceListWidget` | QListWidget | widgets/source_list.py:15 |
| `StepperSpinBox` | QDoubleSpinBox | widgets/stepper.py:17 |
| `UpdateBanner` | QWidget | widgets/update_banner.py:13 |
| `WipeCompareWidget` | QWidget | widgets/wipe_compare.py:114 |
| `WorkspaceSplitter` | QSplitter | widgets/workspace.py:112 |

## objectName / dynamic property conventions (openfocus ctl surface)

- `setObjectName` values (84): `mutedLabel`×30, `primaryButton`×7, `dialogButtonBar`×5, `secondaryButton`×4, `panelControlBar`×4, `errorLabel`×3, `labelPreview`×3, `action_upload_to_gallery`×2, `result_canvas_context_menu`×2, `paramDisclosureButton`×2, `iconActionButton`×2, `duplicate`×2, `btn_gallery_reveal_download`×1, `communityDialog`×1, `communityScroll`×1, `communityContent`×1, `communityLink`×1, `licenseDocumentDialog`×1, `aboutDialog`×1, `contactInstitution`×1, `accountDialog`×1, `accountScrollHost`×1, `sectionTitle`×1, `recommendedPill`×1, `sectionLabel`×1, `hubNavDivider`×1, `livePreviewDialog`×1, `livePreviewOverlay`×1, `mosaicScanPreview`×1, `mosaicScanStart`×1, `rawDevelopDialog`×1, `rawPreviewCard`×1, `rawPreviewTitle`×1, `rawPreviewStage`×1, `rawPreviewCanvas`×1, `rawStatusBadge`×1, `rawControlsScroll`×1, `rawValueLabel`×1, `renderQueueDialog`×1, `renderSubstacksDialog`×1
- `setProperty` keys: `controlId`×98, `primary`×6, `compactSpin`×5, `trans_key`×5, `textRole`×4, `emphasized`×2, `hasSample`×2, `sourceBadge`×2, `hasUnreadDot`×1, `unreadCount`×1, `communityUrl`×1, `recommended`×1, `chip`×1, `settingsFilterLiveStatus`×1, `unavailableReason`×1, `compare_method`×1, `liked`×1, `method_id`×1, `state`×1, `role`×1, `helpTopic`×1, `parameterHelp`×1, `activeIndicator`×1, `confirmationPrimary`×1, `reasonKey`×1
- `controlId` appears in: controllers/_manager_common.py:53, controllers/gallery_controller.py:1014, controllers/gallery_controller.py:619, controllers/gallery_controller.py:634, controllers/label_manager.py:86, controllers/output_manager.py:1643, controllers/source_manager.py:1916, dialogs/account_center.py:959, dialogs/account_center.py:964, dialogs/advanced_settings.py:127, dialogs/advanced_settings.py:167, dialogs/advanced_settings.py:177, dialogs/advanced_settings.py:270, dialogs/advanced_settings.py:287, dialogs/advanced_settings.py:306, dialogs/advanced_settings.py:330, dialogs/advanced_settings.py:344, dialogs/advanced_settings.py:639, dialogs/advanced_settings.py:713, dialogs/advanced_settings.py:723

## QSS selectors seen in style strings

`QPushButton:checked`, `QPushButton:focus`, `QPushButton:disabled`, `QDialog`, `QLabel, QCheckBox`, `QWidget`

## Locales

__init__.py, _catalog.py, _extra.py, _retouch_macro.py, catalog, context_help_i18n.py, de.py, depth_measurement_i18n.py, en.py, export_3d_i18n.py, fr.py, gallery_i18n.py, it.py, ko.py, live_preview_i18n.py, nl.py, pl.py, pro_exports_i18n.py, pt.py, ru.py, video_ffmpeg_i18n.py, watch_templates_i18n.py, zh.py

Migration rule (SPEC Milestone 4): Liquid* replacements must keep the Qt base
class, `objectName`, `controlId` property, and signal names so `openfocus ctl`
keeps working unchanged.
