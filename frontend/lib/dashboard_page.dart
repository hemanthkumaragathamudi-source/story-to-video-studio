import 'dart:async';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'api_client.dart';
import 'models.dart';
import 'services/api_key_storage.dart';
import 'settings_page.dart';
import 'widgets/assets_panel.dart';
import 'widgets/audio_studio_panel.dart';
import 'widgets/character_outfits_section.dart';
import 'widgets/character_refs_strip.dart';
import 'widgets/scene_characters_section.dart';
import 'widgets/video_prepare_panel.dart';
import 'widgets/confirm_dialog.dart';
import 'widgets/document_panel.dart';
import 'widgets/jobs_panel.dart';
import 'widgets/paste_story_editor.dart';
import 'widgets/production_mode_bar.dart';
import 'widgets/readiness_card.dart';
import 'widgets/shots_section.dart';
import 'widgets/story_analysis_card.dart';
import 'widgets/subtitles_panel.dart';
import 'widgets/workflow_strip.dart';

class _Palette {
  static bool _isDark = true;

  static void sync(BuildContext context) {
    _isDark = Theme.of(context).brightness == Brightness.dark;
  }

  static Color get bg => _isDark ? const Color(0xFF0A0A0A) : const Color(0xFFF7F7F7);
  static Color get surface => _isDark ? const Color(0xFF141414) : const Color(0xFFFFFFFF);
  static Color get subtle => _isDark ? const Color(0xFF1F1F1F) : const Color(0xFFF0F0F0);
  static Color get border => _isDark ? const Color(0xFF2B2B2B) : const Color(0xFFE0E0E0);
  static Color get borderStrong => _isDark ? const Color(0xFFE5E5E5) : const Color(0xFF1A1A1A);
  static Color get ink => _isDark ? const Color(0xFFF5F5F5) : const Color(0xFF0A0A0A);
  static Color get inkSecondary => _isDark ? const Color(0xFFB5B5B5) : const Color(0xFF595959);
  static Color get inkMuted => _isDark ? const Color(0xFF7D7D7D) : const Color(0xFF8C8C8C);
  static Color get inverseInk => _isDark ? const Color(0xFF0A0A0A) : const Color(0xFFFFFFFF);
}

class DashboardPage extends StatefulWidget {
  const DashboardPage({
    super.key,
    this.apiClient,
    this.apiKeyStorage,
    this.themeMode = ThemeMode.dark,
    this.onThemeModeChanged,
  });

  final StudioApiClient? apiClient;
  final ApiKeyStorage? apiKeyStorage;
  final ThemeMode themeMode;
  final ValueChanged<ThemeMode>? onThemeModeChanged;

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  late StudioApiClient _api;
  late final bool _ownsApiClient;
  late final ApiKeyStorage _keyStorage;
  final TextEditingController _titleController = TextEditingController();
  final TextEditingController _storyFilenameController =
      TextEditingController();
  final TextEditingController _charNameController = TextEditingController();
  final TextEditingController _charDescController = TextEditingController();
  final TextEditingController _charVoiceController = TextEditingController();
  final TextEditingController _charBodyTypeController = TextEditingController();
  final TextEditingController _charHeightController = TextEditingController();
  final TextEditingController _charHairController = TextEditingController();
  final TextEditingController _charOutfitController = TextEditingController();
  final TextEditingController _charArtStyleController = TextEditingController();
  final TextEditingController _charFacialFeaturesController =
      TextEditingController();
  final TextEditingController _charEyeColorController = TextEditingController();
  final TextEditingController _charRoleController = TextEditingController();
  final TextEditingController _charConsistencyNotesController =
      TextEditingController();
  String _charConsistencyMode = 'locked';
  final TextEditingController _charVoiceRateController =
      TextEditingController(text: '+0%');
  final TextEditingController _charVoicePitchController =
      TextEditingController(text: '+0Hz');
  String _charVoiceProvider = 'edge_tts';

  Map<ApiKeyProvider, String> _apiKeys = <ApiKeyProvider, String>{
    for (final provider in ApiKeyProvider.values) provider: '',
  };

  final List<StudioProject> _projects = <StudioProject>[];
  String? _selectedProjectId;
  bool _loadingProjects = false;
  bool _creatingProject = false;
  String? _projectsLoadError;

  bool _loadingScenes = false;
  bool _generatingScenes = false;
  bool _analyzingPanel = false;
  String? _scenesError;
  final Map<String, String> _splitProviders = <String, String>{};
  final Map<String, PanelAnalyzeResult> _lastPanelResults =
      <String, PanelAnalyzeResult>{};

  bool _loadingCharacters = false;
  bool _savingCharacter = false;
  final Set<int> _deletingCharacterIds = <int>{};
  final Set<int> _uploadingCharacterRefIds = <int>{};
  final Map<int, int> _characterRefVersions = <int, int>{};
  final Set<String> _deletingSceneKeys = <String>{};
  String? _charactersError;
  List<TtsVoice> _ttsVoices = <TtsVoice>[];
  List<TtsVoice> _curatedVoices = <TtsVoice>[];
  List<TtsVoice> _allEnglishVoices = <TtsVoice>[];
  bool _showAllEnglishVoices = false;
  bool _loadingVoices = false;
  bool _previewingVoice = false;
  Process? _activePreviewProcess;
  String? _selectedVoiceId;

  final Set<String> _generatingKeyframeKeys = <String>{};
  final Set<String> _uploadingKeyframeKeys = <String>{};
  final Map<String, String> _keyframeErrors = <String, String>{};
  final Map<String, int> _keyframeVersions = <String, int>{};

  final Set<String> _generatingAudioKeys = <String>{};
  final Map<String, AudioInfo> _audioOutcomes = <String, AudioInfo>{};
  final Map<String, String> _audioErrors = <String, String>{};
  final Map<String, int> _audioVersions = <String, int>{};

  final Set<String> _renderingClipKeys = <String>{};
  final Map<String, RenderInfo> _renderOutcomes = <String, RenderInfo>{};
  final Map<String, String> _renderErrors = <String, String>{};
  final Map<String, int> _clipVersions = <String, int>{};

  final Set<String> _exportingProjectIds = <String>{};
  final Map<String, ExportInfo> _exportOutcomes = <String, ExportInfo>{};
  final Map<String, String> _exportErrors = <String, String>{};
  final Map<String, int> _exportVersions = <String, int>{};

  Timer? _jobsPollTimer;
  List<StudioJob> _projectJobs = <StudioJob>[];
  ProjectReadiness? _readiness;

  bool? _ffmpegAvailable;

  HealthStatus? _health;
  bool _checkingHealth = false;

  PlatformFile? _selectedFile;
  int? _selectedFileSize;
  bool _pasteStoryMode = false;
  final TextEditingController _pasteStoryFilenameController =
      TextEditingController(text: 'story.txt');
  final TextEditingController _pasteStoryTextController = TextEditingController();
  bool _isUploading = false;
  UploadResult? _lastUploadResult;
  String? _uploadError;
  String? _projectError;

  @override
  void initState() {
    super.initState();
    _ownsApiClient = widget.apiClient == null;
    _api = widget.apiClient ?? StudioApiClient();
    _keyStorage = widget.apiKeyStorage ?? ApiKeyStorage();
    _titleController.addListener(() => setState(() {}));
    _storyFilenameController.addListener(() => setState(() {}));
    _initBackendAndHealth();
    _loadApiKeys();
  }

  Future<void> _initBackendAndHealth() async {
    if (_ownsApiClient) {
      try {
        final saved = await _keyStorage.loadBackendUrl();
        if (saved != null && validateBackendUrl(saved) == null) {
          final normalized = normalizeBackendUrl(saved);
          if (normalized != _api.baseUrl && mounted) {
            _api.dispose();
            _api = StudioApiClient(baseUrl: normalized);
          }
        }
      } catch (_) {
        // Keep default/dart-define URL if storage cannot be read.
      }
    }
    if (mounted) {
      await _checkBackendHealth();
    }
  }

  @override
  void dispose() {
    _jobsPollTimer?.cancel();
    _titleController.dispose();
    _storyFilenameController.dispose();
    _pasteStoryFilenameController.dispose();
    _pasteStoryTextController.dispose();
    _charNameController.dispose();
    _charDescController.dispose();
    _charVoiceController.dispose();
    _charBodyTypeController.dispose();
    _charHeightController.dispose();
    _charHairController.dispose();
    _charOutfitController.dispose();
    _charArtStyleController.dispose();
    _charFacialFeaturesController.dispose();
    _charEyeColorController.dispose();
    _charRoleController.dispose();
    _charConsistencyNotesController.dispose();
    _charVoiceRateController.dispose();
    _charVoicePitchController.dispose();
    if (_ownsApiClient) {
      _api.dispose();
    }
    super.dispose();
  }

  String _sceneKey(String projectId, int sceneNumber) =>
      '$projectId::$sceneNumber';

  Future<void> _loadApiKeys() async {
    try {
      final stored = await _keyStorage.loadAll();
      if (!mounted) {
        return;
      }
      setState(() {
        _apiKeys = stored;
      });
    } catch (_) {
      // Keep existing in-memory map if secure storage read fails.
    }
  }

  Future<void> _openSettings() async {
    final activeProj = _selectedProject;
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => SettingsPage(
          themeMode: widget.themeMode,
          onThemeModeChanged: widget.onThemeModeChanged ?? (_) {},
          apiKeyStorage: _keyStorage,
          currentBackendUrl: _api.baseUrl,
          activeProjectId: activeProj?.id,
          activeProjectTitle: activeProj?.title,
          onBackendUrlChanged: (newUrl) {
            if (!mounted || !_ownsApiClient) {
              return;
            }
            if (validateBackendUrl(newUrl) != null) {
              return;
            }
            final normalized = normalizeBackendUrl(newUrl);
            if (normalized != _api.baseUrl) {
              _api.dispose();
              setState(() {
                _api = StudioApiClient(baseUrl: normalized);
              });
              _checkBackendHealth();
            }
          },
        ),
      ),
    );
    if (!mounted) {
      return;
    }
    await _loadApiKeys();
  }

  StudioProject? get _selectedProject {
    if (_selectedProjectId == null) {
      return null;
    }
    for (final project in _projects) {
      if (project.id == _selectedProjectId) {
        return project;
      }
    }
    return null;
  }

  Future<void> _checkBackendHealth() async {
    setState(() {
      _checkingHealth = true;
    });

    final status = await _api.checkHealth();
    if (!mounted) {
      return;
    }

    setState(() {
      _health = status;
      _checkingHealth = false;
      if (!status.isOnline) {
        _ffmpegAvailable = null;
      }
    });

    if (status.isOnline) {
      await Future.wait<void>(<Future<void>>[
        _checkFfmpeg(),
        _loadTtsVoices(),
        _loadProjects(),
      ]);
    } else if (_projects.isEmpty) {
      await _loadProjects();
    }
  }

  Future<void> _loadTtsVoices({bool showAllEnglish = false}) async {
    setState(() {
      _loadingVoices = true;
    });
    try {
      final voices = showAllEnglish
          ? await _api.getVoices(all: true, locale: 'en-')
          : await _api.getVoices(all: false);
      if (!mounted) {
        return;
      }
      setState(() {
        if (showAllEnglish) {
          _allEnglishVoices = voices;
        } else {
          _curatedVoices = voices;
        }
        _showAllEnglishVoices = showAllEnglish;
        _ttsVoices = voices;
        _loadingVoices = false;
        if (_selectedVoiceId != null &&
            !voices.any((v) => v.id == _selectedVoiceId)) {
          _selectedVoiceId = null;
        }
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _loadingVoices = false;
        if (!showAllEnglish) {
          _ttsVoices = <TtsVoice>[];
        }
      });
    }
  }

  Future<void> _setVoiceLibraryMode(bool showAllEnglish) async {
    if (showAllEnglish && _allEnglishVoices.isNotEmpty) {
      setState(() {
        _showAllEnglishVoices = true;
        _ttsVoices = _allEnglishVoices;
      });
      return;
    }
    if (!showAllEnglish && _curatedVoices.isNotEmpty) {
      setState(() {
        _showAllEnglishVoices = false;
        _ttsVoices = _curatedVoices;
      });
      return;
    }
    await _loadTtsVoices(showAllEnglish: showAllEnglish);
  }

  Future<void> _previewSelectedVoice(
    String? voiceId, {
    String rate = '+0%',
    String pitch = '+0Hz',
    String provider = 'edge_tts',
    void Function(String?)? onError,
    void Function(bool)? onBusy,
  }) async {
    final targetVoice = (voiceId ?? '').trim().isNotEmpty
        ? voiceId!.trim()
        : 'en-US-AndrewNeural';

    if (onBusy != null) {
      onBusy(true);
    } else {
      setState(() {
        _previewingVoice = true;
        _charactersError = null;
      });
    }

    try {
      final bytes = await _api.previewVoice(
        targetVoice,
        rate: rate,
        pitch: pitch,
        provider: provider,
      );
      if (!mounted) {
        return;
      }
      final ext = provider == 'edge_tts' ? 'mp3' : 'wav';
      final tempFile = File(
        '${Directory.systemTemp.path}${Platform.pathSeparator}s2v_voice_preview.$ext',
      );
      await tempFile.writeAsBytes(bytes, flush: true);

      if (Platform.isWindows) {
        try {
          _activePreviewProcess?.kill();
        } catch (_) {}
        // Wait for natural media duration (up to 30s) instead of cutting off at 6s.
        _activePreviewProcess = await Process.start(
          'powershell',
          <String>[
            '-NoProfile',
            '-WindowStyle',
            'Hidden',
            '-Command',
            'Add-Type -AssemblyName PresentationCore; '
                r'$p = New-Object System.Windows.Media.MediaPlayer; '
                r'$p.Open([uri]::new($env:S2V_PREVIEW_PATH)); '
                r'$p.Play(); '
                r'$elapsed = 0; '
                r'while ($elapsed -lt 30) { '
                r'Start-Sleep -Milliseconds 250; '
                r'$elapsed += 0.25; '
                r'if ($p.NaturalDuration.HasTimeSpan -and $p.Position -ge $p.NaturalDuration.TimeSpan) { break } '
                r'} '
                r'$p.Close()',
          ],
          environment: <String, String>{
            'S2V_PREVIEW_PATH': tempFile.path,
          },
        );
      }

      if (onError != null) {
        onError(null);
      }
    } on ApiException catch (e) {
      if (onError != null) {
        onError(e.message);
      } else if (mounted) {
        setState(() {
          _charactersError = e.message;
        });
      }
    } catch (e) {
      final msg = 'Unable to preview voice: $e';
      if (onError != null) {
        onError(msg);
      } else if (mounted) {
        setState(() {
          _charactersError = msg;
        });
      }
    } finally {
      if (onBusy != null) {
        onBusy(false);
      } else if (mounted) {
        setState(() {
          _previewingVoice = false;
        });
      }
    }
  }

  Future<void> _confirmAndDeleteScene(
    StudioProject project,
    Scene scene,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          backgroundColor: _Palette.surface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(6),
            side: BorderSide(color: _Palette.border),
          ),
          title: Text(
            'Delete Scene ${scene.sceneNumber}?',
            style: TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              color: _Palette.ink,
            ),
          ),
          content: Text(
            'Remove "${scene.title}" and its local keyframe, audio, and clip files? Other scenes will not be affected.',
            style: TextStyle(
              fontSize: 13,
              color: _Palette.inkSecondary,
            ),
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(dialogContext).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(dialogContext).pop(true),
              child: const Text('Delete'),
            ),
          ],
        );
      },
    );

    if (confirmed != true || !mounted) {
      return;
    }

    final key = _sceneKey(project.id, scene.sceneNumber);
    if (_deletingSceneKeys.contains(key)) {
      return;
    }

    setState(() {
      _deletingSceneKeys.add(key);
      _scenesError = null;
    });

    try {
      await _api.deleteScene(
        projectId: project.id,
        sceneNumber: scene.sceneNumber,
      );
      if (!mounted) {
        return;
      }

      setState(() {
        project.scenes.removeWhere((s) => s.sceneNumber == scene.sceneNumber);
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
        _deletingSceneKeys.remove(key);
        _keyframeErrors.remove(key);
        _audioErrors.remove(key);
        _audioOutcomes.remove(key);
        _renderErrors.remove(key);
        _renderOutcomes.remove(key);
        _clipVersions.remove(key);
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _deletingSceneKeys.remove(key);
        _scenesError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _deletingSceneKeys.remove(key);
        _scenesError = 'Unable to delete scene: $e';
      });
    }
  }

  String _voiceLabelFor(String voiceId) {
    for (final voice in <TtsVoice>[..._ttsVoices, ..._allEnglishVoices, ..._curatedVoices]) {
      if (voice.id == voiceId) {
        return voice.label;
      }
    }
    return voiceId;
  }

  Future<void> _checkFfmpeg() async {
    try {
      final available = await _api.checkFfmpegAvailable();
      if (!mounted) {
        return;
      }
      setState(() {
        _ffmpegAvailable = available;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _ffmpegAvailable = null;
      });
    }
  }

  Future<void> _renderSceneClip(
    StudioProject project,
    Scene scene, {
    bool confirmPaid = false,
  }) async {
    final key = _sceneKey(project.id, scene.sceneNumber);
    if (_renderingClipKeys.contains(key)) {
      return;
    }

    setState(() {
      _renderingClipKeys.add(key);
      _renderErrors.remove(key);
      _renderOutcomes.remove(key);
    });

    try {
      final result = await _api.renderSceneClip(
        projectId: project.id,
        sceneNumber: scene.sceneNumber,
        runwayKey: _apiKeys[ApiKeyProvider.runway],
        confirmPaid: confirmPaid,
      );
      if (!mounted) {
        return;
      }

      if (result.render.rendered) {
        final idx = project.scenes.indexWhere(
          (s) => s.sceneNumber == result.scene.sceneNumber,
        );
        if (idx >= 0) {
          project.scenes[idx] = result.scene;
        }
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
        _clipVersions[key] = DateTime.now().millisecondsSinceEpoch;
      }

      setState(() {
        _renderingClipKeys.remove(key);
        _renderOutcomes[key] = result.render;
        _renderErrors.remove(key);
        if (result.render.ffmpegAvailable != null) {
          _ffmpegAvailable = result.render.ffmpegAvailable;
        }
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      if (e.isApprovalRequired && !confirmPaid) {
        setState(() => _renderingClipKeys.remove(key));
        final estUsd = (e.estimate?['estimated_usd'] as num?)?.toDouble() ?? 0.0;
        final provider = (e.estimate?['provider'] ?? 'runway').toString();
        final dur = (e.estimate?['duration_seconds'] ?? scene.durationSeconds).toString();
        final approved = await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            backgroundColor: _Palette.surface,
            title: const Text('Confirm Paid Video Render'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'Scene ${scene.sceneNumber} (${dur}s) will call paid provider "$provider".',
                ),
                const SizedBox(height: 8),
                Text(
                  'Estimated cost: \$${estUsd.toStringAsFixed(2)} USD',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontFamily: 'monospace',
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'Estimated only — verify actual billing in your provider dashboard. '
                  'Switch to Free Local mode for \$0.00 FFmpeg rendering.',
                  style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
                ),
              ],
            ),
            actions: <Widget>[
              OutlinedButton(
                onPressed: () => Navigator.of(ctx).pop(false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.of(ctx).pop(true),
                child: const Text('Approve & Render'),
              ),
            ],
          ),
        );
        if (approved == true && mounted) {
          await _renderSceneClip(project, scene, confirmPaid: true);
        }
        return;
      }
      setState(() {
        _renderingClipKeys.remove(key);
        _renderErrors[key] = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _renderingClipKeys.remove(key);
        _renderErrors[key] = 'Unable to render scene clip: $e';
      });
    }
  }

  Future<void> _exportFinalVideo(StudioProject project) async {
    if (_exportingProjectIds.contains(project.id)) {
      return;
    }

    setState(() {
      _exportingProjectIds.add(project.id);
      _exportErrors.remove(project.id);
      _exportOutcomes.remove(project.id);
    });

    try {
      final result = await _api.exportProjectVideo(project.id);
      if (!mounted) {
        return;
      }

      if (result.export.assembled) {
        project.finalVideoPath =
            result.project.finalVideoPath ?? result.export.outputPath;
        project.exportStale = result.project.exportStale;
        project.exportUpdatedAt = result.project.exportUpdatedAt;
        project.lastExportValidation =
            result.validation ?? result.project.lastExportValidation;
      }

      setState(() {
        _exportingProjectIds.remove(project.id);
        _exportOutcomes[project.id] = result.export;
        _exportErrors.remove(project.id);
        if (result.export.ffmpegAvailable != null) {
          _ffmpegAvailable = result.export.ffmpegAvailable;
        }
        if (result.export.assembled) {
          _exportVersions[project.id] = DateTime.now().millisecondsSinceEpoch;
        }
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _exportingProjectIds.remove(project.id);
        _exportErrors[project.id] = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _exportingProjectIds.remove(project.id);
        _exportErrors[project.id] = 'Unable to export final video: $e';
      });
    }
  }

  Future<void> _loadProjects() async {
    if (_loadingProjects) {
      return;
    }
    setState(() {
      _loadingProjects = true;
      _projectsLoadError = null;
    });

    try {
      final fetched = await _api.listProjects();
      if (!mounted) {
        return;
      }

      // Preserve in-memory upload history & last split filename across refreshes.
      final existingById = <String, StudioProject>{
        for (final project in _projects) project.id: project,
      };
      final merged = fetched.map((project) {
        final previous = existingById[project.id];
        if (previous != null) {
          project.uploads.addAll(previous.uploads);
          project.scenes.addAll(previous.scenes);
          project.characters.addAll(previous.characters);
          project.lastSplitFilename = previous.lastSplitFilename;
        }
        return project;
      }).toList();

      String? nextSelectedId = _selectedProjectId;
      if (nextSelectedId == null ||
          !merged.any((p) => p.id == nextSelectedId)) {
        nextSelectedId = merged.isNotEmpty ? merged.first.id : null;
      }

      setState(() {
        _projects
          ..clear()
          ..addAll(merged);
        _selectedProjectId = nextSelectedId;
        _loadingProjects = false;
        _projectsLoadError = null;
      });

      if (nextSelectedId != null) {
        await Future.wait<void>(<Future<void>>[
          _fetchProjectScenes(nextSelectedId),
          _fetchProjectCharacters(nextSelectedId),
        ]);
      }
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _loadingProjects = false;
        _projectsLoadError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _loadingProjects = false;
        _projectsLoadError = 'Unable to load projects: $e';
      });
    }
  }

  Future<void> _selectProject(StudioProject project) async {
    _jobsPollTimer?.cancel();
    setState(() {
      _selectedProjectId = project.id;
      _lastUploadResult = null;
      _uploadError = null;
      _scenesError = null;
      _charactersError = null;
      _projectJobs = <StudioJob>[];
      _readiness = null;
      _storyFilenameController.text = project.latestStoryFilename ?? '';
      _pasteStoryFilenameController.text = 'story.txt';
      _pasteStoryTextController.clear();
    });
    await Future.wait<void>(<Future<void>>[
      _fetchProjectScenes(project.id),
      _fetchProjectCharacters(project.id),
      _fetchProjectJobs(project.id),
      _fetchReadiness(project.id),
      _fetchPersistedUploads(project),
    ]);
  }

  Future<void> _fetchPersistedUploads(StudioProject project) async {
    try {
      final uploads = await _api.listUploads(project.id);
      if (!mounted || _selectedProjectId != project.id) {
        return;
      }
      setState(() {
        project.uploads
          ..clear()
          ..addAll(uploads);
        if (_storyFilenameController.text.trim().isEmpty &&
            project.latestStoryFilename != null) {
          _storyFilenameController.text = project.latestStoryFilename!;
        }
      });
    } catch (_) {
      // Non-fatal; keep existing in-memory upload history.
    }
  }

  void _syncJobsPolling(String projectId) {
    final hasActive = _projectJobs.any((j) => j.isActive);
    if (hasActive && _jobsPollTimer == null) {
      _jobsPollTimer = Timer.periodic(
        const Duration(seconds: 2),
        (_) {
          if (!mounted || _selectedProjectId != projectId) {
            _jobsPollTimer?.cancel();
            _jobsPollTimer = null;
            return;
          }
          _fetchProjectJobs(projectId, fromPoll: true);
        },
      );
    } else if (!hasActive && _jobsPollTimer != null) {
      _jobsPollTimer?.cancel();
      _jobsPollTimer = null;
    }
  }

  Future<void> _fetchProjectJobs(
    String projectId, {
    bool fromPoll = false,
  }) async {
    try {
      final hadActive = _projectJobs.any((j) => j.isActive);
      final jobs = await _api.listJobs(projectId);
      if (!mounted || _selectedProjectId != projectId) {
        return;
      }
      setState(() {
        _projectJobs = jobs;
      });
      _syncJobsPolling(projectId);
      final nowHasActive = jobs.any((j) => j.isActive);
      if (fromPoll && hadActive && !nowHasActive) {
        await Future.wait<void>(<Future<void>>[
          _fetchProjectScenes(projectId),
          _loadProjects(),
          _fetchReadiness(projectId),
        ]);
      }
    } catch (_) {
      _jobsPollTimer?.cancel();
      _jobsPollTimer = null;
    }
  }

  Future<void> _fetchReadiness(String projectId) async {
    try {
      final data = await _api.getReadiness(projectId);
      if (!mounted || _selectedProjectId != projectId) {
        return;
      }
      setState(() {
        _readiness = data;
      });
    } catch (_) {
      // Non-fatal.
    }
  }

  Future<void> _enqueueBatchJob(StudioProject project, String jobType) async {
    setState(() {
      _scenesError = null;
    });
    try {
      await _api.enqueueJob(
        projectId: project.id,
        jobType: jobType,
        replaceSvg: jobType == 'generate_keyframes_batch',
        elevenLabsKey: _apiKeys[ApiKeyProvider.elevenLabs],
        runwayKey: _apiKeys[ApiKeyProvider.runway],
      );
      await _fetchProjectJobs(project.id);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _scenesError = e.message;
        });
      }
    }
  }

  Future<void> _cancelJob(String jobId) async {
    final project = _selectedProject;
    if (project == null) {
      return;
    }
    try {
      await _api.cancelJob(jobId);
      await _fetchProjectJobs(project.id);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _scenesError = e.message);
      }
    }
  }

  Future<void> _retryJob(String jobId) async {
    final project = _selectedProject;
    if (project == null) {
      return;
    }
    try {
      await _api.retryJob(
        jobId,
        elevenLabsKey: _apiKeys[ApiKeyProvider.elevenLabs],
        runwayKey: _apiKeys[ApiKeyProvider.runway],
      );
      await _fetchProjectJobs(project.id);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _scenesError = e.message);
      }
    }
  }

  Future<void> _openLocalPreview(
    StudioProject project,
    String relativePath,
  ) async {
    try {
      await _api.openPreview(
        projectId: project.id,
        relativePath: relativePath,
      );
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _scenesError = e.message);
      }
    }
  }

  Future<void> _uploadProjectMusic(StudioProject project) async {
    try {
      final picked = await FilePicker.pickFile(
        dialogTitle: 'Select background music (.mp3, .wav)',
        type: FileType.custom,
        allowedExtensions: const <String>['mp3', 'wav'],
      );
      final filePath = picked?.path;
      if (filePath == null || filePath.isEmpty || !mounted) {
        return;
      }
      final updated = await _api.uploadProjectMusic(
        projectId: project.id,
        filePath: filePath,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        project.musicPath = updated.musicPath;
        project.musicVolume = updated.musicVolume;
        project.exportStale = updated.exportStale;
      });
      await _fetchReadiness(project.id);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _exportErrors[project.id] = e.message);
      }
    }
  }

  void _showSnack(String message) {
    if (!mounted) {
      return;
    }
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(message),
          duration: const Duration(seconds: 3),
        ),
      );
  }

  Future<void> _openExportsFolder(StudioProject project) async {
    final targetDir = project.exportOutputDir?.trim().isNotEmpty == true
        ? project.exportOutputDir!.trim()
        : '${Directory.current.parent.path}${Platform.pathSeparator}storage'
            '${Platform.pathSeparator}projects${Platform.pathSeparator}${project.id}'
            '${Platform.pathSeparator}exports';
    if (Platform.isWindows) {
      try {
        final d = Directory(targetDir);
        if (!d.existsSync()) {
          _showSnack('Exports folder does not exist yet. Export a video first.');
          return;
        }
        await Process.start('explorer.exe', <String>[d.path]);
      } catch (e) {
        _showSnack('Unable to open folder: $e');
      }
    } else {
      _showSnack('Folder: $targetDir');
    }
  }

  Future<void> _openSceneVfxDialog(StudioProject project, Scene scene) async {
    final selected = Set<String>.from(scene.effects.keys);
    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: _Palette.surface,
          title: Text('Scene ${scene.sceneNumber} VFX'),
          content: SizedBox(
            width: 420,
            child: Wrap(
              spacing: 6,
              runSpacing: 6,
              children: <Widget>[
                for (final fx in kVfxKeys)
                  FilterChip(
                    label: Text(fx, style: const TextStyle(fontSize: 11)),
                    selected: selected.contains(fx),
                    onSelected: (on) {
                      setDialog(() {
                        if (on) {
                          selected.add(fx);
                        } else {
                          selected.remove(fx);
                        }
                      });
                    },
                    selectedColor: _Palette.ink,
                    labelStyle: TextStyle(
                      color: selected.contains(fx)
                          ? _Palette.surface
                          : _Palette.ink,
                    ),
                    backgroundColor: _Palette.subtle,
                    side: BorderSide(color: _Palette.border),
                    visualDensity: VisualDensity.compact,
                  ),
              ],
            ),
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Save VFX'),
            ),
          ],
        ),
      ),
    );
    if (saved == true && mounted) {
      try {
        final upd = await _api.updateScene(
          projectId: project.id,
          sceneNumber: scene.sceneNumber,
          updates: <String, dynamic>{
            'effects': <String, bool>{for (final fx in selected) fx: true},
          },
        );
        if (mounted) {
          setState(() {
            final idx =
                project.scenes.indexWhere((s) => s.sceneNumber == upd.sceneNumber);
            if (idx >= 0) {
              project.scenes[idx] = upd;
            }
          });
          _showSnack('Updated VFX for Scene ${scene.sceneNumber}.');
        }
      } catch (e) {
        _showSnack('Failed saving VFX: $e');
      }
    }
  }

  Future<void> _removeProjectMusic(StudioProject project) async {
    final confirmed = await showConfirmDialog(
      context,
      title: 'Remove Background Music',
      message:
          'Remove "${project.musicFilename ?? 'background music'}" from this project?',
      confirmLabel: 'Remove',
    );
    if (!confirmed || !mounted) {
      return;
    }
    try {
      final updated = await _api.removeProjectMusic(project.id);
      if (!mounted) {
        return;
      }
      setState(() {
        project.musicPath = updated.musicPath;
        project.exportStale = updated.exportStale;
      });
      await _fetchReadiness(project.id);
      _showSnack('Background music removed.');
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _exportErrors[project.id] = e.message);
      }
    }
  }

  Future<void> _openAddOrEditSceneDialog(
    StudioProject project, {
    Scene? existing,
  }) async {
    final titleCtrl = TextEditingController(text: existing?.title ?? '');
    final narrationCtrl = TextEditingController(text: existing?.narration ?? '');
    final promptCtrl = TextEditingController(text: existing?.visualPrompt ?? '');
    final angleCtrl = TextEditingController(
      text: existing?.cameraAngle ?? 'medium shot',
    );
    final durCtrl = TextEditingController(
      text: (existing?.durationSeconds ?? 5).toString(),
    );
    final selectedCharIds = <int>{
      ...(existing?.characterIds ?? const <int>[]),
    };

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: _Palette.surface,
          title: Text(
            existing == null
                ? 'Add Scene'
                : 'Edit Scene ${existing.sceneNumber}',
          ),
          content: SizedBox(
            width: 500,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  TextField(
                    controller: titleCtrl,
                    decoration: const InputDecoration(labelText: 'Scene title'),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: narrationCtrl,
                    maxLines: 3,
                    decoration: const InputDecoration(
                      labelText: 'Narration / Dialogue (Speaker: line)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: promptCtrl,
                    maxLines: 2,
                    decoration: const InputDecoration(labelText: 'Visual prompt'),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: TextField(
                          controller: angleCtrl,
                          decoration:
                              const InputDecoration(labelText: 'Camera angle'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 120,
                        child: TextField(
                          controller: durCtrl,
                          keyboardType: TextInputType.number,
                          decoration:
                              const InputDecoration(labelText: 'Duration (s)'),
                        ),
                      ),
                    ],
                  ),
                  if (project.characters.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 10),
                    Text(
                      'Assigned Characters (empty = all)',
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                        color: _Palette.inkSecondary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Wrap(
                      spacing: 6,
                      runSpacing: 4,
                      children: project.characters.map((c) {
                        final selected = selectedCharIds.contains(c.id);
                        return FilterChip(
                          label: Text(c.name),
                          selected: selected,
                          onSelected: (v) {
                            setDialog(() {
                              if (v) {
                                selectedCharIds.add(c.id);
                              } else {
                                selectedCharIds.remove(c.id);
                              }
                            });
                          },
                        );
                      }).toList(),
                    ),
                  ],
                ],
              ),
            ),
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(existing == null ? 'Add Scene' : 'Save'),
            ),
          ],
        ),
      ),
    );

    if (confirmed == true && mounted) {
      final title = titleCtrl.text.trim();
      final dur = (int.tryParse(durCtrl.text.trim()) ?? 5).clamp(1, 60);
      if (title.isEmpty) {
        setState(() => _scenesError = 'Scene title must not be empty.');
      } else {
        try {
          if (existing == null) {
            final created = await _api.createScene(
              projectId: project.id,
              title: title,
              narration: narrationCtrl.text.trim(),
              visualPrompt: promptCtrl.text.trim(),
              cameraAngle: angleCtrl.text.trim().isEmpty
                  ? 'medium shot'
                  : angleCtrl.text.trim(),
              durationSeconds: dur,
              characterIds: selectedCharIds.isEmpty
                  ? null
                  : selectedCharIds.toList(),
            );
            setState(() {
              project.scenes.add(created);
              if (project.finalVideoPath != null) {
                project.exportStale = true;
              }
            });
          } else {
            final updated = await _api.updateScene(
              projectId: project.id,
              sceneNumber: existing.sceneNumber,
              updates: <String, dynamic>{
                'title': title,
                'narration': narrationCtrl.text.trim(),
                'visual_prompt': promptCtrl.text.trim(),
                'camera_angle': angleCtrl.text.trim().isEmpty
                    ? 'medium shot'
                    : angleCtrl.text.trim(),
                'duration_seconds': dur,
                'character_ids': selectedCharIds.isEmpty
                    ? null
                    : selectedCharIds.toList(),
              },
            );
            final idx = project.scenes
                .indexWhere((s) => s.sceneNumber == updated.sceneNumber);
            if (idx >= 0) {
              setState(() {
                project.scenes[idx] = updated;
                if (project.finalVideoPath != null) {
                  project.exportStale = true;
                }
              });
            }
          }
          await _fetchReadiness(project.id);
        } on ApiException catch (e) {
          if (mounted) {
            setState(() => _scenesError = e.message);
          }
        }
      }
    }

    titleCtrl.dispose();
    narrationCtrl.dispose();
    promptCtrl.dispose();
    angleCtrl.dispose();
    durCtrl.dispose();
  }

  Future<void> _duplicateScene(StudioProject project, Scene scene) async {
    try {
      final copy = await _api.duplicateScene(
        projectId: project.id,
        sceneNumber: scene.sceneNumber,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        project.scenes.add(copy);
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
      });
      await _fetchReadiness(project.id);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _scenesError = e.message);
      }
    }
  }

  Future<void> _moveScene(
    StudioProject project,
    int index,
    int delta,
  ) async {
    final targetIndex = index + delta;
    if (targetIndex < 0 || targetIndex >= project.scenes.length) {
      return;
    }
    final order = project.scenes.map((s) => s.sceneNumber).toList();
    final moved = order.removeAt(index);
    order.insert(targetIndex, moved);
    try {
      final updated = await _api.reorderScenes(
        projectId: project.id,
        sceneNumbers: order,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        project.scenes
          ..clear()
          ..addAll(updated);
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
      });
      await _fetchReadiness(project.id);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _scenesError = e.message);
      }
    }
  }

  Future<void> _fetchProjectCharacters(String projectId) async {
    setState(() {
      _loadingCharacters = true;
      _charactersError = null;
    });

    try {
      final characters = await _api.listCharacters(projectId);
      if (!mounted) {
        return;
      }

      for (final project in _projects) {
        if (project.id == projectId) {
          project.characters
            ..clear()
            ..addAll(characters);
          break;
        }
      }

      if (_selectedProjectId != projectId) {
        return;
      }

      setState(() {
        _loadingCharacters = false;
        _charactersError = null;
      });
    } on ApiException catch (e) {
      if (!mounted || _selectedProjectId != projectId) {
        return;
      }
      setState(() {
        _loadingCharacters = false;
        _charactersError = e.message;
      });
    } catch (e) {
      if (!mounted || _selectedProjectId != projectId) {
        return;
      }
      setState(() {
        _loadingCharacters = false;
        _charactersError = 'Unable to load characters: $e';
      });
    }
  }

  Future<void> _addCharacter() async {
    final project = _selectedProject;
    if (project == null || _savingCharacter) {
      return;
    }

    final name = _charNameController.text.trim();
    if (name.isEmpty) {
      setState(() {
        _charactersError = 'Enter a character name.';
      });
      return;
    }

    final description = _charDescController.text.trim();
    final voicePreset = _ttsVoices.isNotEmpty
        ? (_selectedVoiceId ?? '').trim()
        : _charVoiceController.text.trim();

    setState(() {
      _savingCharacter = true;
      _charactersError = null;
    });

    try {
      final created = await _api.addCharacter(
        projectId: project.id,
        name: name,
        description: description,
        voicePreset: voicePreset.isEmpty ? null : voicePreset,
        voiceRate: _charVoiceRateController.text.trim(),
        voicePitch: _charVoicePitchController.text.trim(),
        voiceProvider: _charVoiceProvider,
        bodyType: _charBodyTypeController.text.trim(),
        height: _charHeightController.text.trim(),
        hair: _charHairController.text.trim(),
        outfit: _charOutfitController.text.trim(),
        artStyle: _charArtStyleController.text.trim(),
        facialFeatures: _charFacialFeaturesController.text.trim(),
        eyeColor: _charEyeColorController.text.trim(),
        characterRole: _charRoleController.text.trim(),
        consistencyMode: _charConsistencyMode,
        consistencyInstructions: _charConsistencyNotesController.text.trim(),
      );
      if (!mounted) {
        return;
      }

      setState(() {
        project.characters.add(created);
        _savingCharacter = false;
        _charactersError = null;
        _charNameController.clear();
        _charDescController.clear();
        _charVoiceController.clear();
        _charVoiceRateController.text = '+0%';
        _charVoicePitchController.text = '+0Hz';
        _charVoiceProvider = 'edge_tts';
        _charBodyTypeController.clear();
        _charHeightController.clear();
        _charHairController.clear();
        _charOutfitController.clear();
        _charArtStyleController.clear();
        _charFacialFeaturesController.clear();
        _charEyeColorController.clear();
        _charRoleController.clear();
        _charConsistencyNotesController.clear();
        _charConsistencyMode = 'locked';
        _selectedVoiceId = null;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _savingCharacter = false;
        _charactersError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _savingCharacter = false;
        _charactersError = 'Unable to add character: $e';
      });
    }
  }

  Future<void> _deleteCharacter(StudioProject project, Character character) async {
    if (_deletingCharacterIds.contains(character.id)) {
      return;
    }

    final confirmed = await showConfirmDialog(
      context,
      title: 'Delete Character',
      message: 'Remove "${character.name}" and its reference data from this project?',
    );
    if (!confirmed || !mounted) {
      return;
    }

    setState(() {
      _deletingCharacterIds.add(character.id);
      _charactersError = null;
    });

    try {
      await _api.deleteCharacter(
        projectId: project.id,
        characterId: character.id,
      );
      if (!mounted) {
        return;
      }

      setState(() {
        project.characters.removeWhere((c) => c.id == character.id);
        _deletingCharacterIds.remove(character.id);
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _deletingCharacterIds.remove(character.id);
        _charactersError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _deletingCharacterIds.remove(character.id);
        _charactersError = 'Unable to delete character: $e';
      });
    }
  }

  Future<void> _uploadCharacterRef(
    StudioProject project,
    Character character,
  ) async {
    if (_uploadingCharacterRefIds.contains(character.id)) {
      return;
    }

    setState(() {
      _charactersError = null;
    });

    try {
      final picked = await FilePicker.pickFile(
        dialogTitle: 'Select reference image for ${character.name}',
        type: FileType.custom,
        allowedExtensions: const <String>['png', 'jpg', 'jpeg'],
      );
      if (picked == null || !mounted) {
        return;
      }

      final filePath = picked.path;
      if (filePath == null || filePath.isEmpty) {
        setState(() {
          _charactersError = 'Selected image does not have a local disk path.';
        });
        return;
      }

      final ext = (picked.extension ?? '').toLowerCase();
      if (!const <String>['png', 'jpg', 'jpeg'].contains(ext)) {
        setState(() {
          _charactersError =
              'Unsupported reference type ".$ext". Allowed: .png, .jpg, .jpeg.';
        });
        return;
      }

      setState(() {
        _uploadingCharacterRefIds.add(character.id);
        _charactersError = null;
      });

      final updated = await _api.uploadCharacterReference(
        projectId: project.id,
        characterId: character.id,
        filePath: filePath,
      );
      if (!mounted) {
        return;
      }

      final idx = project.characters.indexWhere((c) => c.id == updated.id);
      if (idx >= 0) {
        project.characters[idx] = updated;
      }

      setState(() {
        _uploadingCharacterRefIds.remove(character.id);
        _characterRefVersions[updated.id] =
            DateTime.now().millisecondsSinceEpoch;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadingCharacterRefIds.remove(character.id);
        _charactersError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadingCharacterRefIds.remove(character.id);
        _charactersError = 'Unable to upload reference image: $e';
      });
    }
  }

  Future<void> _openEditCharacterDialog(
    StudioProject project,
    Character character,
  ) async {
    final descCtrl = TextEditingController(text: character.description);
    final voiceCtrl = TextEditingController(text: character.voicePreset ?? '');
    final voiceRateCtrl = TextEditingController(text: character.voiceRate);
    final voicePitchCtrl = TextEditingController(text: character.voicePitch);
    String selectedVoiceProvider =
        kVoiceProviders.contains(character.voiceProvider)
            ? character.voiceProvider
            : 'edge_tts';
    final bodyCtrl = TextEditingController(text: character.bodyType ?? '');
    final heightCtrl = TextEditingController(text: character.height ?? '');
    final hairCtrl = TextEditingController(text: character.hair ?? '');
    final outfitCtrl = TextEditingController(text: character.outfit ?? '');
    final styleCtrl = TextEditingController(text: character.artStyle ?? '');
    final accessoriesCtrl =
        TextEditingController(text: character.accessories ?? '');
    final personalityCtrl =
        TextEditingController(text: character.personality ?? '');
    final facialFeaturesCtrl =
        TextEditingController(text: character.facialFeatures ?? '');
    final eyeColorCtrl = TextEditingController(text: character.eyeColor ?? '');
    final roleCtrl = TextEditingController(text: character.characterRole ?? '');
    final consistencyNotesCtrl =
        TextEditingController(text: character.consistencyInstructions ?? '');
    String selectedConsistencyMode =
        kConsistencyModes.contains(character.consistencyMode)
            ? character.consistencyMode
            : 'locked';
    List<CharacterOutfit> dialogOutfits = <CharacterOutfit>[];
    String? selectedVoice = _ttsVoices.any((v) => v.id == character.voicePreset)
        ? character.voicePreset
        : null;
    bool saving = false;
    bool previewingInDialog = false;
    String? dialogError;

    try {
      final savedCharacter = await showDialog<Character>(
        context: context,
        builder: (dialogContext) {
          return StatefulBuilder(
            builder: (context, setDialogState) {
              Future<void> save() async {
                if (saving) {
                  return;
                }
                setDialogState(() {
                  saving = true;
                  dialogError = null;
                });

                final voiceValue = _ttsVoices.isNotEmpty
                    ? selectedVoice
                    : voiceCtrl.text.trim();
                final updates = <String, dynamic>{
                  'description': descCtrl.text.trim(),
                  'voice_preset': (voiceValue == null || voiceValue.isEmpty)
                      ? null
                      : voiceValue,
                  'voice_rate': voiceRateCtrl.text.trim().isEmpty
                      ? '+0%'
                      : voiceRateCtrl.text.trim(),
                  'voice_pitch': voicePitchCtrl.text.trim().isEmpty
                      ? '+0Hz'
                      : voicePitchCtrl.text.trim(),
                  'voice_provider': selectedVoiceProvider,
                  'body_type': bodyCtrl.text.trim().isEmpty
                      ? null
                      : bodyCtrl.text.trim(),
                  'height': heightCtrl.text.trim().isEmpty
                      ? null
                      : heightCtrl.text.trim(),
                  'hair':
                      hairCtrl.text.trim().isEmpty ? null : hairCtrl.text.trim(),
                  'outfit': outfitCtrl.text.trim().isEmpty
                      ? null
                      : outfitCtrl.text.trim(),
                  'art_style': styleCtrl.text.trim().isEmpty
                      ? null
                      : styleCtrl.text.trim(),
                  'accessories': accessoriesCtrl.text.trim().isEmpty
                      ? null
                      : accessoriesCtrl.text.trim(),
                  'personality': personalityCtrl.text.trim().isEmpty
                      ? null
                      : personalityCtrl.text.trim(),
                  'facial_features': facialFeaturesCtrl.text.trim().isEmpty
                      ? null
                      : facialFeaturesCtrl.text.trim(),
                  'eye_color': eyeColorCtrl.text.trim().isEmpty
                      ? null
                      : eyeColorCtrl.text.trim(),
                  'character_role': roleCtrl.text.trim().isEmpty
                      ? null
                      : roleCtrl.text.trim(),
                  'consistency_mode': selectedConsistencyMode,
                  'consistency_instructions':
                      consistencyNotesCtrl.text.trim().isEmpty
                          ? null
                          : consistencyNotesCtrl.text.trim(),
                };

                try {
                  final updated = await _api.updateCharacter(
                    projectId: project.id,
                    characterId: character.id,
                    updates: updates,
                  );
                  if (dialogContext.mounted) {
                    Navigator.of(dialogContext).pop(updated);
                  }
                } on ApiException catch (e) {
                  setDialogState(() {
                    saving = false;
                    dialogError = e.message;
                  });
                } catch (e) {
                  setDialogState(() {
                    saving = false;
                    dialogError = 'Unable to update character: $e';
                  });
                }
              }

              return AlertDialog(
                backgroundColor: _Palette.surface,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(6),
                  side: BorderSide(color: _Palette.border),
                ),
                title: Text(
                  'Edit ${character.name}',
                  style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w700,
                    color: _Palette.ink,
                  ),
                ),
                content: SizedBox(
                  width: 520,
                  child: SingleChildScrollView(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        TextField(
                          controller: descCtrl,
                          enabled: !saving,
                          minLines: 1,
                          maxLines: 2,
                          decoration: const InputDecoration(
                            labelText: 'Visual description',
                          ),
                        ),
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 6,
                          runSpacing: 4,
                          children: <Widget>[
                            ChoiceChip(
                              label: Text(
                                _curatedVoices.isEmpty
                                    ? 'Curated'
                                    : 'Curated (${_curatedVoices.length})',
                                style: const TextStyle(fontSize: 11),
                              ),
                              selected: !_showAllEnglishVoices,
                              onSelected: (saving || _loadingVoices)
                                  ? null
                                  : (_) async {
                                      await _setVoiceLibraryMode(false);
                                      setDialogState(() {
                                        if (selectedVoice != null &&
                                            !_ttsVoices.any((v) => v.id == selectedVoice)) {
                                          selectedVoice = null;
                                        }
                                      });
                                    },
                            ),
                            ChoiceChip(
                              label: Text(
                                _allEnglishVoices.isEmpty
                                    ? 'All English'
                                    : 'All English (${_allEnglishVoices.length})',
                                style: const TextStyle(fontSize: 11),
                              ),
                              selected: _showAllEnglishVoices,
                              onSelected: (saving || _loadingVoices)
                                  ? null
                                  : (_) async {
                                      await _setVoiceLibraryMode(true);
                                      setDialogState(() {
                                        if (selectedVoice != null &&
                                            !_ttsVoices.any((v) => v.id == selectedVoice)) {
                                          selectedVoice = null;
                                        }
                                      });
                                    },
                            ),
                          ],
                        ),
                        const SizedBox(height: 8),
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: <Widget>[
                            Expanded(
                              child: _ttsVoices.isEmpty
                                  ? TextField(
                                      controller: voiceCtrl,
                                      enabled: !saving,
                                      decoration: const InputDecoration(
                                        labelText: 'Voice preset (optional)',
                                      ),
                                    )
                                  : DropdownButtonFormField<String>(
                                      key: ValueKey<String>(
                                        'edit-voice-${_ttsVoices.length}-${selectedVoice ?? 'none'}',
                                      ),
                                      initialValue: selectedVoice,
                                      isExpanded: true,
                                      dropdownColor: _Palette.surface,
                                      style: TextStyle(
                                        fontSize: 12,
                                        color: _Palette.ink,
                                      ),
                                      decoration: const InputDecoration(
                                        labelText: 'Voice preset (optional)',
                                      ),
                                      hint: Text(
                                        'Default (Andrew — Male, US)',
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(
                                          fontSize: 12,
                                          color: _Palette.inkMuted,
                                        ),
                                      ),
                                      items: _ttsVoices
                                          .map(
                                            (voice) => DropdownMenuItem<String>(
                                              value: voice.id,
                                              child: Text(
                                                voice.label,
                                                overflow: TextOverflow.ellipsis,
                                                style: TextStyle(
                                                  fontSize: 12,
                                                  color: _Palette.ink,
                                                ),
                                              ),
                                            ),
                                          )
                                          .toList(),
                                      onChanged: saving
                                          ? null
                                          : (value) {
                                              setDialogState(() {
                                                selectedVoice = value;
                                              });
                                            },
                                    ),
                            ),
                            const SizedBox(width: 8),
                            OutlinedButton.icon(
                              onPressed: (previewingInDialog || saving)
                                  ? null
                                  : () {
                                      final chosen = _ttsVoices.isNotEmpty
                                          ? selectedVoice
                                          : voiceCtrl.text.trim();
                                      _previewSelectedVoice(
                                        chosen,
                                        rate: voiceRateCtrl.text.trim(),
                                        pitch: voicePitchCtrl.text.trim(),
                                        provider: selectedVoiceProvider,
                                        onBusy: (busy) {
                                          if (dialogContext.mounted) {
                                            setDialogState(() {
                                              previewingInDialog = busy;
                                            });
                                          }
                                        },
                                        onError: (err) {
                                          if (dialogContext.mounted) {
                                            setDialogState(() {
                                              dialogError = err;
                                            });
                                          }
                                        },
                                      );
                                    },
                              style: OutlinedButton.styleFrom(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                  vertical: 12,
                                ),
                                minimumSize: Size.zero,
                                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                                textStyle: const TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              icon: previewingInDialog
                                  ? SizedBox(
                                      width: 14,
                                      height: 14,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                        color: _Palette.ink,
                                      ),
                                    )
                                  : const Icon(Icons.play_arrow_rounded, size: 17),
                              label: Text(
                                previewingInDialog ? 'Loading...' : 'Preview',
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: TextField(
                                controller: voiceRateCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Voice rate',
                                  hintText: '+0% (-50..+50%)',
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: TextField(
                                controller: voicePitchCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Voice pitch',
                                  hintText: '+0Hz (-30..+30Hz)',
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: DropdownButtonFormField<String>(
                                initialValue: selectedVoiceProvider,
                                isExpanded: true,
                                dropdownColor: _Palette.surface,
                                decoration: const InputDecoration(
                                  labelText: 'Voice provider',
                                ),
                                items: kVoiceProviders
                                    .map(
                                      (p) => DropdownMenuItem<String>(
                                        value: p,
                                        child: Text(
                                          p,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(fontSize: 11),
                                        ),
                                      ),
                                    )
                                    .toList(),
                                onChanged: saving
                                    ? null
                                    : (v) {
                                        if (v != null) {
                                          setDialogState(
                                            () => selectedVoiceProvider = v,
                                          );
                                        }
                                      },
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: TextField(
                                controller: bodyCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Body type / build',
                                  hintText: 'e.g. lean athletic',
                                ),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: TextField(
                                controller: heightCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Height',
                                  hintText: 'e.g. 178 cm',
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: TextField(
                                controller: hairCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Hair',
                                  hintText: 'e.g. spiky silver hair',
                                ),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: TextField(
                                controller: outfitCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Outfit',
                                  hintText: 'e.g. dark high-collar coat',
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: styleCtrl,
                          enabled: !saving,
                          decoration: const InputDecoration(
                            labelText: 'Art style',
                            hintText: 'e.g. sharp anime cel shading',
                          ),
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: TextField(
                                controller: accessoriesCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Accessories',
                                  hintText: 'e.g. glasses, silver dagger',
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: TextField(
                                controller: personalityCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Personality',
                                  hintText: 'e.g. calm, analytical',
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: TextField(
                                controller: eyeColorCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Eye color',
                                  hintText: 'e.g. sharp gray',
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: TextField(
                                controller: roleCtrl,
                                enabled: !saving,
                                decoration: const InputDecoration(
                                  labelText: 'Character role',
                                  hintText: 'e.g. protagonist',
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: facialFeaturesCtrl,
                          enabled: !saving,
                          decoration: const InputDecoration(
                            labelText: 'Facial features',
                            hintText: 'e.g. faint scar over left eyebrow',
                          ),
                        ),
                        const SizedBox(height: 10),
                        DropdownButtonFormField<String>(
                          initialValue: selectedConsistencyMode,
                          isExpanded: true,
                          dropdownColor: _Palette.surface,
                          decoration: const InputDecoration(
                            labelText: 'Consistency mode',
                          ),
                          items: kConsistencyModes
                              .map(
                                (m) => DropdownMenuItem<String>(
                                  value: m,
                                  child: Text(
                                    m,
                                    style: const TextStyle(fontSize: 12),
                                  ),
                                ),
                              )
                              .toList(),
                          onChanged: saving
                              ? null
                              : (v) {
                                  if (v != null) {
                                    setDialogState(
                                      () => selectedConsistencyMode = v,
                                    );
                                  }
                                },
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: consistencyNotesCtrl,
                          enabled: !saving,
                          minLines: 1,
                          maxLines: 2,
                          decoration: const InputDecoration(
                            labelText: 'Consistency instructions',
                            hintText: 'e.g. Always keep high collar and scar visible',
                          ),
                        ),
                        const SizedBox(height: 12),
                        CharacterOutfitsSection(
                          api: _api,
                          projectId: project.id,
                          characterId: character.id,
                          surfaceColor: _Palette.surface,
                          borderColor: _Palette.border,
                          subtleColor: _Palette.subtle,
                          inkColor: _Palette.ink,
                          secondaryColor: _Palette.inkSecondary,
                          mutedColor: _Palette.inkMuted,
                          onOutfitsChanged: (list) {
                            setDialogState(() => dialogOutfits = list);
                          },
                        ),
                        const SizedBox(height: 12),
                        CharacterRefsStrip(
                          api: _api,
                          projectId: project.id,
                          characterId: character.id,
                          borderColor: _Palette.border,
                          subtleColor: _Palette.subtle,
                          inkColor: _Palette.ink,
                          secondaryColor: _Palette.inkSecondary,
                          mutedColor: _Palette.inkMuted,
                          outfits: dialogOutfits,
                        ),
                        if (dialogError != null) ...<Widget>[
                          const SizedBox(height: 10),
                          SelectableText(
                            dialogError!,
                            style: TextStyle(
                              fontSize: 12,
                              color: _Palette.inkSecondary,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                actions: <Widget>[
                  OutlinedButton(
                    onPressed:
                        saving ? null : () => Navigator.of(dialogContext).pop(),
                    child: const Text('Cancel'),
                  ),
                  FilledButton(
                    onPressed: saving ? null : save,
                    child: Text(saving ? 'Saving...' : 'Save Changes'),
                  ),
                ],
              );
            },
          );
        },
      );

      if (savedCharacter != null && mounted) {
        final idx =
            project.characters.indexWhere((c) => c.id == savedCharacter.id);
        if (idx >= 0) {
          final previousVoice = (project.characters[idx].voicePreset ?? '').trim();
          final updatedVoice = (savedCharacter.voicePreset ?? '').trim();
          setState(() {
            project.characters[idx] = savedCharacter;
            if (previousVoice != updatedVoice && project.finalVideoPath != null) {
              project.exportStale = true;
            }
          });
        }
      }
    } finally {
      descCtrl.dispose();
      voiceCtrl.dispose();
      voiceRateCtrl.dispose();
      voicePitchCtrl.dispose();
      bodyCtrl.dispose();
      heightCtrl.dispose();
      hairCtrl.dispose();
      outfitCtrl.dispose();
      styleCtrl.dispose();
      accessoriesCtrl.dispose();
      personalityCtrl.dispose();
      facialFeaturesCtrl.dispose();
      eyeColorCtrl.dispose();
      roleCtrl.dispose();
      consistencyNotesCtrl.dispose();
    }
  }

  Future<void> _generateKeyframe(StudioProject project, Scene scene) async {
    final key = _sceneKey(project.id, scene.sceneNumber);
    if (_generatingKeyframeKeys.contains(key)) {
      return;
    }

    setState(() {
      _generatingKeyframeKeys.add(key);
      _keyframeErrors.remove(key);
    });

    try {
      final updated = await _api.generateSceneKeyframe(
        projectId: project.id,
        sceneNumber: scene.sceneNumber,
      );
      if (!mounted) {
        return;
      }

      final idx = project.scenes.indexWhere(
        (s) => s.sceneNumber == updated.sceneNumber,
      );
      if (idx >= 0) {
        project.scenes[idx] = updated;
      }

      setState(() {
        _generatingKeyframeKeys.remove(key);
        _keyframeErrors.remove(key);
        _renderOutcomes.remove(key);
        _renderErrors.remove(key);
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
        _keyframeVersions[key] = DateTime.now().millisecondsSinceEpoch;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _generatingKeyframeKeys.remove(key);
        _keyframeErrors[key] = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _generatingKeyframeKeys.remove(key);
        _keyframeErrors[key] = 'Unable to generate keyframe: $e';
      });
    }
  }

  Future<void> _uploadKeyframeImage(StudioProject project, Scene scene) async {
    final key = _sceneKey(project.id, scene.sceneNumber);
    if (_uploadingKeyframeKeys.contains(key)) {
      return;
    }

    setState(() {
      _keyframeErrors.remove(key);
    });

    try {
      final picked = await FilePicker.pickFile(
        dialogTitle: 'Select PNG/JPG keyframe for Scene ${scene.sceneNumber}',
        type: FileType.custom,
        allowedExtensions: const <String>['png', 'jpg', 'jpeg'],
      );

      if (picked == null || !mounted) {
        return;
      }

      final filePath = picked.path;
      if (filePath == null || filePath.isEmpty) {
        setState(() {
          _keyframeErrors[key] =
              'Selected file does not have a local disk path.';
        });
        return;
      }

      final ext = (picked.extension ?? '').toLowerCase();
      if (!const <String>['png', 'jpg', 'jpeg'].contains(ext)) {
        setState(() {
          _keyframeErrors[key] =
              'Unsupported keyframe type ".$ext". Allowed: .png, .jpg, .jpeg.';
        });
        return;
      }

      setState(() {
        _uploadingKeyframeKeys.add(key);
        _keyframeErrors.remove(key);
      });

      final updated = await _api.uploadSceneKeyframe(
        projectId: project.id,
        sceneNumber: scene.sceneNumber,
        filePath: filePath,
      );
      if (!mounted) {
        return;
      }

      final idx = project.scenes.indexWhere(
        (s) => s.sceneNumber == updated.sceneNumber,
      );
      if (idx >= 0) {
        project.scenes[idx] = updated;
      }

      setState(() {
        _uploadingKeyframeKeys.remove(key);
        _keyframeErrors.remove(key);
        _renderOutcomes.remove(key);
        _renderErrors.remove(key);
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
        _keyframeVersions[key] = DateTime.now().millisecondsSinceEpoch;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadingKeyframeKeys.remove(key);
        _keyframeErrors[key] = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadingKeyframeKeys.remove(key);
        _keyframeErrors[key] = 'Unable to upload keyframe: $e';
      });
    }
  }

  Future<void> _generateSceneAudio(StudioProject project, Scene scene) async {
    final key = _sceneKey(project.id, scene.sceneNumber);
    if (_generatingAudioKeys.contains(key)) {
      return;
    }

    setState(() {
      _generatingAudioKeys.add(key);
      _audioErrors.remove(key);
    });

    try {
      final result = await _api.generateSceneAudio(
        projectId: project.id,
        sceneNumber: scene.sceneNumber,
        elevenLabsKey: _apiKeys[ApiKeyProvider.elevenLabs],
      );
      if (!mounted) {
        return;
      }

      final idx = project.scenes.indexWhere(
        (s) => s.sceneNumber == result.scene.sceneNumber,
      );
      if (idx >= 0) {
        project.scenes[idx] = result.scene;
      }

      setState(() {
        _generatingAudioKeys.remove(key);
        _audioOutcomes[key] = result.audio;
        _audioErrors.remove(key);
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
        _audioVersions[key] = DateTime.now().millisecondsSinceEpoch;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _generatingAudioKeys.remove(key);
        _audioErrors[key] = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _generatingAudioKeys.remove(key);
        _audioErrors[key] = 'Unable to generate audio: $e';
      });
    }
  }

  Future<void> _fetchProjectScenes(String projectId) async {
    setState(() {
      _loadingScenes = true;
      _scenesError = null;
    });

    try {
      final scenes = await _api.getProjectScenes(projectId);
      if (!mounted) {
        return;
      }

      for (final project in _projects) {
        if (project.id == projectId) {
          project.scenes
            ..clear()
            ..addAll(scenes);
          break;
        }
      }

      if (_selectedProjectId != projectId) {
        return;
      }

      setState(() {
        _loadingScenes = false;
        _scenesError = null;
      });
    } on ApiException catch (e) {
      if (!mounted || _selectedProjectId != projectId) {
        return;
      }
      setState(() {
        _loadingScenes = false;
        _scenesError = e.message;
      });
    } catch (e) {
      if (!mounted || _selectedProjectId != projectId) {
        return;
      }
      setState(() {
        _loadingScenes = false;
        _scenesError = 'Unable to load scenes: $e';
      });
    }
  }

  Future<void> _generateScenes() async {
    final project = _selectedProject;
    if (project == null || _generatingScenes) {
      return;
    }

    final manualFilename = _storyFilenameController.text.trim();
    final filename = manualFilename.isNotEmpty
        ? manualFilename
        : project.latestStoryFilename;

    bool? confirmReplace;
    if (project.scenes.isNotEmpty) {
      try {
        final impact = await _api.getSplitImpact(project.id);
        if (!mounted) {
          return;
        }
        if (impact['has_destructive_impact'] == true) {
          final sc = impact['scene_count'] ?? 0;
          final sh = impact['shot_count'] ?? 0;
          final ca = impact['assignment_count'] ?? 0;
          final cl = impact['rendered_clip_count'] ?? 0;
          final confirmed = await showConfirmDialog(
            context,
            title: 'Replace Existing Storyboard?',
            message:
                'Re-splitting this story will replace $sc scene(s), delete $sh shot(s) '
                'and $ca character assignment(s), and unlink $cl rendered clip(s). Continue?',
            confirmLabel: 'Replace',
          );
          if (!confirmed || !mounted) {
            return;
          }
          confirmReplace = true;
        }
      } catch (_) {
        // Proceed with normal backend handling if impact check fails.
      }
    }

    setState(() {
      _generatingScenes = true;
      _scenesError = null;
    });

    try {
      final result = await _api.splitStoryIntoScenes(
        projectId: project.id,
        filename: filename,
        geminiKey: _apiKeys[ApiKeyProvider.gemini],
        groqKey: _apiKeys[ApiKeyProvider.groq],
        confirmReplace: confirmReplace,
      );
      if (!mounted) {
        return;
      }

      project.scenes
        ..clear()
        ..addAll(result.scenes);
      project.lastSplitFilename = result.filename;
      if (project.finalVideoPath != null) {
        project.exportStale = true;
      }
      if (result.providerUsed != null && result.providerUsed!.isNotEmpty) {
        _splitProviders[project.id] = result.providerUsed!;
      }

      if (_selectedProjectId != project.id) {
        setState(() {
          _generatingScenes = false;
        });
        return;
      }

      if (_storyFilenameController.text.trim().isEmpty &&
          result.filename.isNotEmpty) {
        _storyFilenameController.text = result.filename;
      }

      setState(() {
        _generatingScenes = false;
        _scenesError = null;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _generatingScenes = false;
        _scenesError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _generatingScenes = false;
        _scenesError = 'Unable to generate scenes: $e';
      });
    }
  }

  Future<void> _analyzeManhwaPanel() async {
    final project = _selectedProject;
    if (project == null || _analyzingPanel) {
      return;
    }

    final geminiKey = (_apiKeys[ApiKeyProvider.gemini] ?? '').trim();
    if (geminiKey.isEmpty) {
      setState(() {
        _scenesError =
            'Add a Gemini API key in Settings (gear icon) before analyzing a manhwa panel.';
      });
      return;
    }

    setState(() {
      _scenesError = null;
    });

    try {
      final picked = await FilePicker.pickFile(
        dialogTitle: 'Select manhwa/comic panel image (.png, .jpg, .jpeg)',
        type: FileType.custom,
        allowedExtensions: const <String>['png', 'jpg', 'jpeg'],
      );

      if (picked == null || !mounted) {
        return;
      }

      final filePath = picked.path;
      if (filePath == null || filePath.isEmpty) {
        setState(() {
          _scenesError = 'Selected panel does not have a local disk path.';
        });
        return;
      }

      final ext = (picked.extension ?? '').toLowerCase();
      if (!const <String>['png', 'jpg', 'jpeg'].contains(ext)) {
        setState(() {
          _scenesError =
              'Unsupported panel type ".$ext". Allowed: .png, .jpg, .jpeg.';
        });
        return;
      }

      setState(() {
        _analyzingPanel = true;
        _scenesError = null;
      });

      final result = await _api.analyzeManhwaPanel(
        projectId: project.id,
        filePath: filePath,
        geminiKey: geminiKey,
      );
      if (!mounted) {
        return;
      }

      final existingIdx = project.scenes.indexWhere(
        (s) => s.sceneNumber == result.scene.sceneNumber,
      );
      if (existingIdx >= 0) {
        project.scenes[existingIdx] = result.scene;
      } else {
        project.scenes.add(result.scene);
        project.scenes.sort(
          (a, b) => a.sceneNumber.compareTo(b.sceneNumber),
        );
      }

      final key = _sceneKey(project.id, result.scene.sceneNumber);
      setState(() {
        _analyzingPanel = false;
        _scenesError = null;
        if (project.finalVideoPath != null) {
          project.exportStale = true;
        }
        _lastPanelResults[project.id] = result;
        _keyframeVersions[key] = DateTime.now().millisecondsSinceEpoch;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _analyzingPanel = false;
        _scenesError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _analyzingPanel = false;
        _scenesError = 'Unable to analyze manhwa panel: $e';
      });
    }
  }

  Future<void> _createProject() async {
    if (_creatingProject) {
      return;
    }

    final title = _titleController.text.trim();
    if (title.isEmpty) {
      setState(() {
        _projectError = 'Enter a project title to continue.';
      });
      return;
    }

    final id = buildUniqueProjectId(title, _projects.map((p) => p.id));

    setState(() {
      _creatingProject = true;
      _projectError = null;
    });

    try {
      final created = await _api.createProject(
        projectId: id,
        title: title,
        style: 'anime',
      );
      if (!mounted) {
        return;
      }

      setState(() {
        _projects.removeWhere((p) => p.id == created.id);
        _projects.insert(0, created);
        _selectedProjectId = created.id;
        _creatingProject = false;
        _projectError = null;
        _projectsLoadError = null;
        _lastUploadResult = null;
        _uploadError = null;
        _scenesError = null;
        _charactersError = null;
        _storyFilenameController.clear();
        _pasteStoryFilenameController.text = 'story.txt';
        _pasteStoryTextController.clear();
        _titleController.clear();
      });

      await Future.wait<void>(<Future<void>>[
        _fetchProjectScenes(created.id),
        _fetchProjectCharacters(created.id),
      ]);
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _creatingProject = false;
        _projectError = e.message;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _creatingProject = false;
        _projectError = 'Failed to create project: $e';
      });
    }
  }

  Future<void> _pickFile() async {
    setState(() {
      _uploadError = null;
    });

    try {
      final picked = await FilePicker.pickFile(
        dialogTitle: 'Select story or comic file',
        type: FileType.custom,
        allowedExtensions: kAllowedUploadExtensions,
      );

      if (picked == null || !mounted) {
        return;
      }

      final ext = picked.extension?.toLowerCase() ?? '';
      if (!kAllowedUploadExtensions.contains(ext)) {
        setState(() {
          _uploadError =
              'Unsupported file type ".$ext". Allowed: ${kAllowedUploadExtensions.map((e) => '.$e').join(', ')}.';
        });
        return;
      }

      final size = picked.lengthSync() ?? await picked.length();
      if (!mounted) {
        return;
      }

      setState(() {
        _selectedFile = picked;
        _selectedFileSize = size;
        _lastUploadResult = null;
        _uploadError = null;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadError = 'Failed to open file picker: $e';
      });
    }
  }

  Future<void> _uploadSelectedFile() async {
    final project = _selectedProject;
    final file = _selectedFile;
    if (project == null || file == null || _isUploading) {
      return;
    }

    setState(() {
      _isUploading = true;
      _uploadError = null;
      _lastUploadResult = null;
    });

    try {
      final result = await _api.uploadFile(
        projectId: project.id,
        filename: file.name,
        filePath: file.path,
        readBytes: file.readAsBytes,
      );

      if (!mounted) {
        return;
      }

      setState(() {
        project.uploads.insert(0, result);
        if (isStoryFilename(result.filename)) {
          _storyFilenameController.text = result.filename;
        }
        _lastUploadResult = result;
        _isUploading = false;
      });
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadError = e.message;
        _isUploading = false;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _uploadError = 'Unexpected upload error: $e';
        _isUploading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    _Palette.sync(context);
    return Scaffold(
      backgroundColor: _Palette.bg,
      body: Column(
        children: <Widget>[
          _buildTopBar(),
          Divider(height: 1, thickness: 1, color: _Palette.border),
          Expanded(
            child: LayoutBuilder(
              builder: (context, constraints) {
                final isWide = constraints.maxWidth >= 820;
                if (isWide) {
                  return Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      SizedBox(
                        width: 320,
                        child: _buildSidebar(),
                      ),
                      VerticalDivider(
                        width: 1,
                        thickness: 1,
                        color: _Palette.border,
                      ),
                      Expanded(child: _buildWorkspace()),
                    ],
                  );
                }

                return ListView(
                  padding: const EdgeInsets.all(20),
                  children: <Widget>[
                    _buildCreateProjectCard(),
                    const SizedBox(height: 16),
                    _buildProjectsListCard(scrollable: false),
                    const SizedBox(height: 20),
                    _buildWorkspaceContent(),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildTopBar() {
    final health = _health;
    final isOnline = health?.isOnline ?? false;
    final statusLabel = _checkingHealth
        ? 'Checking...'
        : health == null
            ? 'Unknown'
            : isOnline
                ? 'Online'
                : 'Offline';
    final modeLabel = health?.providerMode ?? 'unknown';

    return Container(
      height: 64,
      color: _Palette.surface,
      padding: const EdgeInsets.symmetric(horizontal: 24),
      child: Row(
        children: <Widget>[
          Container(
            height: 28,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            decoration: BoxDecoration(
              color: _Palette.ink,
              borderRadius: BorderRadius.circular(4),
            ),
            alignment: Alignment.center,
            child: Text(
              'SVS',
              style: TextStyle(
                color: _Palette.inverseInk,
                fontWeight: FontWeight.w700,
                fontSize: 12,
                letterSpacing: 0.8,
              ),
            ),
          ),
          const SizedBox(width: 12),
          Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'SVS',
                style: TextStyle(
                  color: _Palette.ink,
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.4,
                ),
              ),
              Text(
                'Local Desktop Workspace',
                style: TextStyle(
                  color: _Palette.inkMuted,
                  fontSize: 11,
                ),
              ),
            ],
          ),
          const Spacer(),
          Tooltip(
            message: _ffmpegAvailable == null
                ? 'Endpoint: ${_api.baseUrl}/system/ffmpeg (status unavailable)'
                : _ffmpegAvailable!
                    ? 'FFmpeg is installed and ready on PATH.'
                    : 'FFmpeg was not detected on PATH.',
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              decoration: BoxDecoration(
                color: _Palette.subtle,
                border: Border.all(
                  color: _ffmpegAvailable == true
                      ? _Palette.borderStrong
                      : _Palette.border,
                ),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Container(
                    width: 7,
                    height: 7,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: _ffmpegAvailable == true
                          ? _Palette.ink
                          : Colors.transparent,
                      border: Border.all(
                        color: _ffmpegAvailable == true
                            ? _Palette.ink
                            : _Palette.inkMuted,
                        width: 1.5,
                      ),
                    ),
                  ),
                  const SizedBox(width: 7),
                  Text(
                    _ffmpegAvailable == null
                        ? 'FFmpeg: --'
                        : _ffmpegAvailable!
                            ? 'FFmpeg: Ready'
                            : 'FFmpeg: Missing',
                    style: TextStyle(
                      color: _Palette.ink,
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(width: 8),
          Tooltip(
            message: health?.errorMessage ??
                'Endpoint: ${_api.baseUrl}/health\nStatus: $statusLabel',
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
              decoration: BoxDecoration(
                color: _Palette.subtle,
                border: Border.all(
                  color: isOnline ? _Palette.borderStrong : _Palette.border,
                ),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: isOnline ? _Palette.ink : Colors.transparent,
                      border: Border.all(
                        color: isOnline ? _Palette.ink : _Palette.inkMuted,
                        width: 1.5,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    'Backend: $statusLabel',
                    style: TextStyle(
                      color: _Palette.ink,
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Container(width: 1, height: 12, color: _Palette.border),
                  const SizedBox(width: 10),
                  Text(
                    'mode: $modeLabel',
                    style: TextStyle(
                      color: _Palette.inkSecondary,
                      fontSize: 12,
                      fontFamily: 'monospace',
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(width: 8),
          IconButton(
            onPressed: _checkingHealth ? null : _checkBackendHealth,
            tooltip: 'Refresh backend health',
            icon: _checkingHealth
                ? SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: _Palette.ink,
                    ),
                  )
                : const Icon(Icons.refresh, size: 18),
            color: _Palette.ink,
          ),
          const SizedBox(width: 4),
          IconButton(
            onPressed: _openSettings,
            tooltip: 'Settings',
            icon: const Icon(Icons.settings_outlined, size: 19),
            color: _Palette.ink,
          ),
        ],
      ),
    );
  }

  Widget _buildSidebar() {
    return Container(
      color: _Palette.surface,
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          _buildCreateProjectCard(),
          const SizedBox(height: 20),
          Expanded(child: _buildProjectsListCard(scrollable: true)),
        ],
      ),
    );
  }

  Widget _buildCreateProjectCard() {
    final previewTitle = _titleController.text.trim();
    final previewId = previewTitle.isEmpty
        ? 'auto-generated on create'
        : buildUniqueProjectId(previewTitle, _projects.map((p) => p.id));

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            'NEW PROJECT',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.2,
              color: _Palette.inkSecondary,
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _titleController,
            enabled: !_creatingProject,
            onSubmitted: (_) => _createProject(),
            decoration: InputDecoration(
              labelText: 'Project title',
              hintText: 'e.g. Rooftop Duel Ch. 1',
              errorText: _projectError,
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: <Widget>[
              Text(
                'ID:',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: _Palette.inkMuted,
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  previewId,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    fontFamily: 'monospace',
                    color: previewTitle.isEmpty
                        ? _Palette.inkMuted
                        : _Palette.ink,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Row(
            children: <Widget>[
              Text(
                'Style:',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: _Palette.inkMuted,
                ),
              ),
              const SizedBox(width: 8),
              _buildTag(kFixedAnimeStyleTag, filled: false),
              const SizedBox(width: 6),
              Text(
                '(fixed)',
                style: TextStyle(fontSize: 11, color: _Palette.inkMuted),
              ),
            ],
          ),
          const SizedBox(height: 14),
          FilledButton.icon(
            onPressed: _creatingProject ? null : _createProject,
            icon: _creatingProject
                ? SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: _Palette.inverseInk,
                    ),
                  )
                : const Icon(Icons.add, size: 16),
            label: Text(_creatingProject ? 'Creating...' : 'Create Project'),
          ),
        ],
      ),
    );
  }

  Widget _buildProjectsListCard({required bool scrollable}) {
    final header = Row(
      children: <Widget>[
        Text(
          'SAVED PROJECTS',
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w700,
            letterSpacing: 1.2,
            color: _Palette.inkSecondary,
          ),
        ),
        const Spacer(),
        if (_loadingProjects)
          SizedBox(
            width: 12,
            height: 12,
            child: CircularProgressIndicator(
              strokeWidth: 1.5,
              color: _Palette.ink,
            ),
          )
        else
          Text(
            '${_projects.length}',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              fontFamily: 'monospace',
              color: _Palette.inkMuted,
            ),
          ),
      ],
    );

    if (_projects.isEmpty) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          header,
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: _Palette.bg,
              border: Border.all(color: _Palette.border),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Text(
              _loadingProjects
                  ? 'Loading saved projects...'
                  : _projectsLoadError ??
                      'No saved projects yet. Create one above to upload a story or comic pages.',
              style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
            ),
          ),
        ],
      );
    }

    Widget buildItem(int index) {
      final project = _projects[index];
      final isSelected = project.id == _selectedProjectId;
      return InkWell(
        onTap: () => _selectProject(project),
        borderRadius: BorderRadius.circular(6),
        child: Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: isSelected ? _Palette.ink : _Palette.surface,
            border: Border.all(
              color: isSelected ? _Palette.ink : _Palette.border,
            ),
            borderRadius: BorderRadius.circular(6),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                project.title,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: isSelected ? _Palette.inverseInk : _Palette.ink,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                project.id,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: isSelected
                      ? _Palette.inverseInk.withAlpha(185)
                      : _Palette.inkMuted,
                ),
              ),
              const SizedBox(height: 8),
              Row(
                children: <Widget>[
                  _buildTag(
                    project.styleTag,
                    filled: isSelected,
                    inverted: isSelected,
                  ),
                  const Spacer(),
                  Text(
                    '${project.uploads.length} file${project.uploads.length == 1 ? '' : 's'}',
                    style: TextStyle(
                      fontSize: 11,
                      color: isSelected
                          ? _Palette.inverseInk.withAlpha(210)
                          : _Palette.inkSecondary,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        header,
        const SizedBox(height: 12),
        if (scrollable)
          Expanded(
            child: ListView.separated(
              itemCount: _projects.length,
              separatorBuilder: (_, _) => const SizedBox(height: 8),
              itemBuilder: (_, index) => buildItem(index),
            ),
          )
        else
          Column(
            children: <Widget>[
              for (var i = 0; i < _projects.length; i++) ...<Widget>[
                buildItem(i),
                if (i < _projects.length - 1) const SizedBox(height: 8),
              ],
            ],
          ),
      ],
    );
  }

  Widget _buildWorkspace() {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(28),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 860),
          child: _buildWorkspaceContent(),
        ),
      ),
    );
  }

  Widget _buildWorkspaceContent() {
    final health = _health;
    final project = _selectedProject;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        if (health != null && !health.isOnline) ...<Widget>[
          _buildOfflineBanner(health),
          const SizedBox(height: 20),
        ],
        if (project == null)
          _buildEmptyWorkspace()
        else ...<Widget>[
          _buildProjectHeaderCard(project),
          const SizedBox(height: 16),
          WorkflowStrip(
            project: project,
            surfaceColor: _Palette.surface,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            mutedColor: _Palette.inkMuted,
          ),
          const SizedBox(height: 20),
          _buildUploadCard(project),
          const SizedBox(height: 20),
          DocumentPanel(
            api: _api,
            project: project,
            geminiKey: _apiKeys[ApiKeyProvider.gemini],
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onChanged: () {
              _fetchProjectScenes(project.id);
              _fetchProjectJobs(project.id);
              _fetchReadiness(project.id);
            },
          ),
          const SizedBox(height: 20),
          StoryAnalysisCard(
            api: _api,
            projectId: project.id,
            geminiKey: _apiKeys[ApiKeyProvider.gemini],
            groqKey: _apiKeys[ApiKeyProvider.groq],
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onCharactersImported: () => _fetchProjectCharacters(project.id),
          ),
          const SizedBox(height: 20),
          _buildCharacterSheetCard(project),
          const SizedBox(height: 20),
          ProductionModeBar(
            api: _api,
            project: project,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onProjectUpdated: (updated) {
              setState(() {
                project.productionMode = updated.productionMode;
                project.aspectRatio = updated.aspectRatio;
                project.offlineMode = updated.offlineMode;
                project.budgetLimitUsd = updated.budgetLimitUsd;
                project.budgetWarnUsd = updated.budgetWarnUsd;
              });
            },
          ),
          AssetsPanel(
            api: _api,
            projectId: project.id,
            scenes: project.scenes,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onAssigned: () => _fetchProjectScenes(project.id),
          ),
          const SizedBox(height: 8),
          _buildStoryboardCard(project),
          const SizedBox(height: 20),
          JobsPanel(
            jobs: _projectJobs,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onCancel: _cancelJob,
            onRetry: _retryJob,
            onRefresh: () => _fetchProjectJobs(project.id),
          ),
          const SizedBox(height: 20),
          AudioStudioPanel(
            api: _api,
            project: project,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onProjectUpdated: (updated) {
              setState(() {
                project.musicVolume = updated.musicVolume;
                project.musicStartSec = updated.musicStartSec;
                project.musicEndSec = updated.musicEndSec;
                project.musicFadeInSec = updated.musicFadeInSec;
                project.musicFadeOutSec = updated.musicFadeOutSec;
                project.musicLoop = updated.musicLoop;
                project.musicDuckingEnabled = updated.musicDuckingEnabled;
                project.musicDuckAmount = updated.musicDuckAmount;
                project.exportStale = updated.exportStale;
              });
            },
          ),
          SubtitlesPanel(
            api: _api,
            project: project,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onProjectUpdated: (updated) {
              setState(() {
                project.subtitleStyle = updated.subtitleStyle;
                project.subtitleMode = updated.subtitleMode;
                project.exportStale = updated.exportStale;
              });
            },
          ),
          _buildExportCard(project),
          const SizedBox(height: 20),
          _buildUploadsHistoryCard(project),
        ],
      ],
    );
  }

  Widget _buildExportCard(StudioProject project) {
    final isExporting = _exportingProjectIds.contains(project.id);
    final exportOutcome = _exportOutcomes[project.id];
    final exportError = _exportErrors[project.id];
    final finalFilename = project.finalVideoFilename;
    final exportVersion = _exportVersions[project.id];
    final renderedClipsCount =
        project.scenes.where((s) => s.clipFilename != null).length;
    final staleClipsCount = project.scenes
        .where((s) => s.clipFilename != null && s.clipStale)
        .length;

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 10,
            runSpacing: 8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Wrap(
                spacing: 8,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  Icon(
                    Icons.movie_outlined,
                    size: 16,
                    color: _Palette.inkSecondary,
                  ),
                  Text(
                    'EXPORT FINAL VIDEO',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 1.2,
                      color: _Palette.inkSecondary,
                    ),
                  ),
                  Text(
                    '$renderedClipsCount / ${project.scenes.length} clip${project.scenes.length == 1 ? '' : 's'} ready'
                    '${staleClipsCount > 0 ? ' ($staleClipsCount outdated)' : ''}',
                    style: TextStyle(
                      fontSize: 11,
                      fontFamily: 'monospace',
                      color: _Palette.inkMuted,
                    ),
                  ),
                  if (project.exportStale && finalFilename != null)
                    _buildTag('OUTDATED', filled: true),
                ],
              ),
              FilledButton.icon(
                onPressed: isExporting ? null : () => _exportFinalVideo(project),
                icon: isExporting
                    ? SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.inverseInk,
                        ),
                      )
                    : const Icon(Icons.video_file_outlined, size: 16),
                label: Text(
                  isExporting
                      ? 'Exporting...'
                      : finalFilename == null
                          ? 'Export Final Video'
                          : 'Re-export Video',
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Concatenates all rendered MP4 scene clips (with narration audio when present) into exports/final.mp4.',
            style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
          ),
          const SizedBox(height: 12),
          ReadinessCard(
            readiness: _readiness,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onRefresh: () => _fetchReadiness(project.id),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              OutlinedButton.icon(
                onPressed: () => _uploadProjectMusic(project),
                icon: const Icon(Icons.music_note_outlined, size: 15),
                label: Text(
                  project.musicFilename == null
                      ? 'Add Music'
                      : 'Replace Music (${project.musicFilename})',
                ),
              ),
              if (project.musicFilename != null)
                OutlinedButton.icon(
                  onPressed: () => _removeProjectMusic(project),
                  icon: const Icon(Icons.close, size: 15),
                  label: const Text('Remove Music'),
                ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              SizedBox(
                width: 118,
                child: DropdownButtonFormField<String>(
                  initialValue: kExportResolutions.contains(project.exportResolution)
                      ? project.exportResolution
                      : '1280x720',
                  decoration: const InputDecoration(
                    labelText: 'Resolution',
                    isDense: true,
                  ),
                  items: kExportResolutions
                      .map(
                        (r) => DropdownMenuItem<String>(
                          value: r,
                          child: Text(r, style: const TextStyle(fontSize: 11)),
                        ),
                      )
                      .toList(),
                  onChanged: (v) async {
                    if (v == null) return;
                    final upd = await _api.updateExportSettings(
                      projectId: project.id,
                      settings: <String, dynamic>{'export_resolution': v},
                    );
                    if (mounted) {
                      setState(() {
                        project.exportResolution = upd.exportResolution;
                        project.exportStale = upd.exportStale;
                      });
                    }
                  },
                ),
              ),
              SizedBox(
                width: 78,
                child: DropdownButtonFormField<int>(
                  initialValue: kExportFpsOptions.contains(project.exportFps)
                      ? project.exportFps
                      : 24,
                  decoration: const InputDecoration(
                    labelText: 'FPS',
                    isDense: true,
                  ),
                  items: kExportFpsOptions
                      .map(
                        (f) => DropdownMenuItem<int>(
                          value: f,
                          child: Text('$f', style: const TextStyle(fontSize: 11)),
                        ),
                      )
                      .toList(),
                  onChanged: (v) async {
                    if (v == null) return;
                    final upd = await _api.updateExportSettings(
                      projectId: project.id,
                      settings: <String, dynamic>{'export_fps': v},
                    );
                    if (mounted) {
                      setState(() {
                        project.exportFps = upd.exportFps;
                        project.exportStale = upd.exportStale;
                      });
                    }
                  },
                ),
              ),
              SizedBox(
                width: 78,
                child: DropdownButtonFormField<int>(
                  initialValue: const <int>[18, 21, 23, 26, 28].contains(project.exportCrf)
                      ? project.exportCrf
                      : 23,
                  decoration: const InputDecoration(
                    labelText: 'CRF',
                    isDense: true,
                  ),
                  items: const <int>[18, 21, 23, 26, 28]
                      .map(
                        (c) => DropdownMenuItem<int>(
                          value: c,
                          child: Text('$c', style: const TextStyle(fontSize: 11)),
                        ),
                      )
                      .toList(),
                  onChanged: (v) async {
                    if (v == null) return;
                    final upd = await _api.updateExportSettings(
                      projectId: project.id,
                      settings: <String, dynamic>{'export_crf': v},
                    );
                    if (mounted) {
                      setState(() {
                        project.exportCrf = upd.exportCrf;
                        project.exportStale = upd.exportStale;
                      });
                    }
                  },
                ),
              ),
              SizedBox(
                width: 90,
                child: DropdownButtonFormField<String>(
                  initialValue: kExportAudioBitrates.contains(project.exportAudioBitrate)
                      ? project.exportAudioBitrate
                      : '128k',
                  decoration: const InputDecoration(
                    labelText: 'Audio',
                    isDense: true,
                  ),
                  items: kExportAudioBitrates
                      .map(
                        (b) => DropdownMenuItem<String>(
                          value: b,
                          child: Text(b, style: const TextStyle(fontSize: 11)),
                        ),
                      )
                      .toList(),
                  onChanged: (v) async {
                    if (v == null) return;
                    final upd = await _api.updateExportSettings(
                      projectId: project.id,
                      settings: <String, dynamic>{'export_audio_bitrate': v},
                    );
                    if (mounted) {
                      setState(() {
                        project.exportAudioBitrate = upd.exportAudioBitrate;
                        project.exportStale = upd.exportStale;
                      });
                    }
                  },
                ),
              ),
              SizedBox(
                width: 112,
                child: DropdownButtonFormField<String>(
                  initialValue: kSubtitleModes.contains(project.subtitleMode)
                      ? project.subtitleMode
                      : 'none',
                  decoration: const InputDecoration(
                    labelText: 'Subtitles',
                    isDense: true,
                  ),
                  items: kSubtitleModes
                      .map(
                        (m) => DropdownMenuItem<String>(
                          value: m,
                          child: Text(m, style: const TextStyle(fontSize: 11)),
                        ),
                      )
                      .toList(),
                  onChanged: (v) async {
                    if (v == null) return;
                    final upd = await _api.updateExportSettings(
                      projectId: project.id,
                      settings: <String, dynamic>{'subtitle_mode': v},
                    );
                    if (mounted) {
                      setState(() {
                        project.subtitleMode = upd.subtitleMode;
                        project.exportStale = upd.exportStale;
                      });
                    }
                  },
                ),
              ),
              OutlinedButton.icon(
                onPressed: () async {
                  final dirUri = await FilePicker.pickDirectory();
                  final dir = dirUri != null && dirUri.isScheme('file')
                      ? dirUri.toFilePath()
                      : dirUri?.path;
                  if (dir == null || dir.isEmpty || !mounted) return;
                  try {
                    final upd = await _api.updateExportSettings(
                      projectId: project.id,
                      settings: <String, dynamic>{'export_output_dir': dir},
                    );
                    if (mounted) {
                      setState(() {
                        project.exportOutputDir = upd.exportOutputDir;
                      });
                    }
                  } catch (e) {
                    if (mounted) {
                      setState(() => _exportErrors[project.id] = e.toString());
                    }
                  }
                },
                icon: const Icon(Icons.folder_open_outlined, size: 15),
                label: Text(
                  project.exportOutputDir == null
                      ? 'Output Folder'
                      : 'Output Set',
                ),
              ),
              OutlinedButton.icon(
                onPressed: () => _enqueueBatchJob(project, 'export_video'),
                icon: const Icon(Icons.playlist_play, size: 15),
                label: const Text('Export via Queue'),
              ),
              if (finalFilename != null)
                OutlinedButton.icon(
                  onPressed: () async {
                    try {
                      final report = await _api.validateExport(
                        projectId: project.id,
                      );
                      if (mounted) {
                        setState(() {
                          project.lastExportValidation = report;
                        });
                      }
                    } catch (e) {
                      if (mounted) {
                        setState(() => _exportErrors[project.id] = e.toString());
                      }
                    }
                  },
                  icon: const Icon(Icons.verified_outlined, size: 15),
                  label: const Text('Validate MP4'),
                ),
              OutlinedButton.icon(
                onPressed: () => _openExportsFolder(project),
                icon: const Icon(Icons.folder_outlined, size: 15),
                label: const Text('Open Exports Folder'),
              ),
            ],
          ),
          if (project.lastExportValidation != null) ...<Widget>[
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: _Palette.subtle,
                border: Border.all(
                  color: project.lastExportValidation!.passed
                      ? _Palette.borderStrong
                      : _Palette.ink,
                ),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Text(
                'Validation: ${project.lastExportValidation!.passed ? "PASSED" : "FAILED"}'
                ' · decode: ${project.lastExportValidation!.decodeCheck}'
                '${project.lastExportValidation!.avDriftSeconds != null ? ' · drift: ${project.lastExportValidation!.avDriftSeconds!.toStringAsFixed(2)}s' : ''}'
                '${project.lastExportValidation!.warnings.isNotEmpty ? ' · ${project.lastExportValidation!.warnings.length} warning(s)' : ''}',
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: _Palette.ink,
                ),
              ),
            ),
          ],
          if (isExporting) ...<Widget>[
            const SizedBox(height: 12),
            LinearProgressIndicator(
              minHeight: 2,
              color: _Palette.ink,
              backgroundColor: _Palette.subtle,
            ),
          ],
          if (exportError != null) ...<Widget>[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    Icons.error_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      exportError,
                      style: TextStyle(
                        fontSize: 12,
                        color: _Palette.inkSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (exportOutcome != null) ...<Widget>[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(
                  color: exportOutcome.assembled
                      ? _Palette.borderStrong
                      : _Palette.border,
                ),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    exportOutcome.assembled
                        ? Icons.check_rounded
                        : Icons.info_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Wrap(
                          spacing: 8,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            _buildTag(exportOutcome.status, filled: false),
                            if (exportOutcome.assembled)
                              Text(
                                '${exportOutcome.scenesIncluded} scene${exportOutcome.scenesIncluded == 1 ? '' : 's'}'
                                '${exportOutcome.durationSeconds != null ? ' · ${exportOutcome.durationSeconds!.toStringAsFixed(1)}s' : ''}'
                                ' · ${formatBytes(exportOutcome.sizeBytes)}',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontFamily: 'monospace',
                                  color: _Palette.inkSecondary,
                                ),
                              ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        SelectableText(
                          exportOutcome.message,
                          style: TextStyle(
                            fontSize: 12,
                            color: _Palette.inkSecondary,
                          ),
                        ),
                        if (exportOutcome.skippedScenes.isNotEmpty) ...<Widget>[
                          const SizedBox(height: 4),
                          SelectableText(
                            'Skipped: ${exportOutcome.skippedScenes.map((s) => 'Scene ${s.sceneNumber} (${s.reason})').join('; ')}',
                            style: TextStyle(
                              fontSize: 11,
                              fontFamily: 'monospace',
                              color: _Palette.inkMuted,
                            ),
                          ),
                        ],
                        if (exportOutcome.details != null) ...<Widget>[
                          const SizedBox(height: 4),
                          SelectableText(
                            exportOutcome.details!,
                            style: TextStyle(
                              fontSize: 11,
                              fontFamily: 'monospace',
                              color: _Palette.inkMuted,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (finalFilename != null) ...<Widget>[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: _Palette.subtle,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                children: <Widget>[
                  Icon(
                    Icons.check_circle_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Wrap(
                          spacing: 8,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            Text(
                              project.exportStale
                                  ? 'Previous export: $finalFilename'
                                  : 'Final video ready: $finalFilename',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                color: _Palette.ink,
                              ),
                            ),
                            if (project.exportStale)
                              _buildTag('OUTDATED', filled: true),
                          ],
                        ),
                        if (project.exportStale) ...<Widget>[
                          const SizedBox(height: 2),
                          Text(
                            'Project changed since last export — re-export recommended.',
                            style: TextStyle(
                              fontSize: 11,
                              color: _Palette.inkSecondary,
                            ),
                          ),
                        ],
                        const SizedBox(height: 2),
                        SelectableText(
                          _api.exportUrl(
                            project.id,
                            finalFilename,
                            version: exportVersion,
                          ),
                          style: TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Open export preview',
                    onPressed: () => _openLocalPreview(
                      project,
                      project.finalVideoPath!,
                    ),
                    icon: const Icon(Icons.play_arrow_rounded, size: 17),
                    color: _Palette.ink,
                  ),
                  IconButton(
                    tooltip: 'Copy export URL',
                    onPressed: () {
                      Clipboard.setData(
                        ClipboardData(
                          text: _api.exportUrl(
                            project.id,
                            finalFilename,
                            version: exportVersion,
                          ),
                        ),
                      );
                    },
                    icon: const Icon(Icons.copy_rounded, size: 15),
                    color: _Palette.ink,
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildCharacterSheetCard(StudioProject project) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(
                Icons.badge_outlined,
                size: 16,
                color: _Palette.inkSecondary,
              ),
              const SizedBox(width: 8),
              Text(
                'CHARACTER SHEET',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: _Palette.inkSecondary,
                ),
              ),
              const Spacer(),
              Text(
                '${project.characters.length}',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  fontFamily: 'monospace',
                  color: _Palette.inkMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Saved character descriptions are passed automatically into generated scene keyframes.',
            style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
          ),
          const SizedBox(height: 14),
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: _Palette.bg,
              border: Border.all(color: _Palette.border),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                TextField(
                  controller: _charNameController,
                  enabled: !_savingCharacter,
                  decoration: const InputDecoration(
                    labelText: 'Character name',
                    hintText: 'e.g. Akira',
                  ),
                ),
                const SizedBox(height: 10),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: <Widget>[
                    Expanded(
                      child: _ttsVoices.isEmpty
                          ? TextField(
                              controller: _charVoiceController,
                              enabled: !_savingCharacter,
                              decoration: const InputDecoration(
                                labelText: 'Voice preset (optional)',
                                hintText: 'e.g. en-US-AndrewNeural',
                              ),
                            )
                          : DropdownButtonFormField<String>(
                              key: ValueKey<String>(
                                'tts-voice-${_ttsVoices.length}-${_selectedVoiceId ?? 'none'}',
                              ),
                              initialValue: _selectedVoiceId,
                              isExpanded: true,
                              dropdownColor: _Palette.surface,
                              style: TextStyle(
                                fontSize: 12,
                                color: _Palette.ink,
                              ),
                              decoration: const InputDecoration(
                                labelText: 'Voice preset (optional)',
                              ),
                              hint: Text(
                                'Default (Andrew — Male, US)',
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                  fontSize: 12,
                                  color: _Palette.inkMuted,
                                ),
                              ),
                              items: _ttsVoices
                                  .map(
                                    (voice) => DropdownMenuItem<String>(
                                      value: voice.id,
                                      child: Text(
                                        voice.label,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(
                                          fontSize: 12,
                                          color: _Palette.ink,
                                        ),
                                      ),
                                    ),
                                  )
                                  .toList(),
                              onChanged: _savingCharacter
                                  ? null
                                  : (value) {
                                      setState(() {
                                        _selectedVoiceId = value;
                                      });
                                    },
                            ),
                    ),
                    const SizedBox(width: 8),
                    OutlinedButton.icon(
                      onPressed: _previewingVoice
                          ? null
                          : () {
                              final chosen = _ttsVoices.isNotEmpty
                                  ? _selectedVoiceId
                                  : _charVoiceController.text.trim();
                              _previewSelectedVoice(chosen);
                            },
                      style: OutlinedButton.styleFrom(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 12,
                        ),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        textStyle: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      icon: _previewingVoice
                          ? SizedBox(
                              width: 14,
                              height: 14,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: _Palette.ink,
                              ),
                            )
                          : const Icon(Icons.play_arrow_rounded, size: 17),
                      label: Text(_previewingVoice ? 'Loading...' : 'Preview'),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    ChoiceChip(
                      label: Text(
                        _curatedVoices.isEmpty
                            ? 'Curated'
                            : 'Curated (${_curatedVoices.length})',
                        style: const TextStyle(fontSize: 11),
                      ),
                      selected: !_showAllEnglishVoices,
                      onSelected: _loadingVoices
                          ? null
                          : (_) => _setVoiceLibraryMode(false),
                    ),
                    ChoiceChip(
                      label: Text(
                        _allEnglishVoices.isEmpty
                            ? 'All English'
                            : 'All English (${_allEnglishVoices.length})',
                        style: const TextStyle(fontSize: 11),
                      ),
                      selected: _showAllEnglishVoices,
                      onSelected: _loadingVoices
                          ? null
                          : (_) => _setVoiceLibraryMode(true),
                    ),
                    if (_loadingVoices)
                      SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.ink,
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _charDescController,
                  enabled: !_savingCharacter,
                  minLines: 1,
                  maxLines: 2,
                  onSubmitted: (_) => _addCharacter(),
                  decoration: const InputDecoration(
                    labelText: 'Visual description',
                    hintText: 'e.g. Silver hair, dark school uniform, determined eyes',
                  ),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: <Widget>[
                    SizedBox(
                      width: 190,
                      child: TextField(
                        controller: _charBodyTypeController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Body type / build',
                          hintText: 'e.g. athletic',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 130,
                      child: TextField(
                        controller: _charHeightController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Height',
                          hintText: 'e.g. 178 cm',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 190,
                      child: TextField(
                        controller: _charHairController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Hair',
                          hintText: 'e.g. spiky black',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 210,
                      child: TextField(
                        controller: _charOutfitController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Outfit',
                          hintText: 'e.g. dark jacket',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 220,
                      child: TextField(
                        controller: _charArtStyleController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Art style',
                          hintText: 'e.g. anime cel shading',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 110,
                      child: TextField(
                        controller: _charVoiceRateController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Voice rate',
                          hintText: '+0%',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 110,
                      child: TextField(
                        controller: _charVoicePitchController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Voice pitch',
                          hintText: '+0Hz',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 145,
                      child: DropdownButtonFormField<String>(
                        initialValue: _charVoiceProvider,
                        isExpanded: true,
                        dropdownColor: _Palette.surface,
                        decoration: const InputDecoration(
                          labelText: 'Voice provider',
                        ),
                        items: kVoiceProviders
                            .map(
                              (p) => DropdownMenuItem<String>(
                                value: p,
                                child: Text(
                                  p,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(fontSize: 12),
                                ),
                              ),
                            )
                            .toList(),
                        onChanged: _savingCharacter
                            ? null
                            : (v) {
                                if (v != null) {
                                  setState(() => _charVoiceProvider = v);
                                }
                              },
                      ),
                    ),
                    SizedBox(
                      width: 145,
                      child: TextField(
                        controller: _charEyeColorController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Eye color',
                          hintText: 'e.g. gray',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 160,
                      child: TextField(
                        controller: _charRoleController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Role',
                          hintText: 'e.g. protagonist',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 220,
                      child: TextField(
                        controller: _charFacialFeaturesController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Facial features',
                          hintText: 'e.g. scar over brow',
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 150,
                      child: DropdownButtonFormField<String>(
                        initialValue: _charConsistencyMode,
                        isExpanded: true,
                        dropdownColor: _Palette.surface,
                        decoration: const InputDecoration(
                          labelText: 'Consistency',
                        ),
                        items: kConsistencyModes
                            .map(
                              (m) => DropdownMenuItem<String>(
                                value: m,
                                child: Text(
                                  m,
                                  style: const TextStyle(fontSize: 12),
                                ),
                              ),
                            )
                            .toList(),
                        onChanged: _savingCharacter
                            ? null
                            : (v) {
                                if (v != null) {
                                  setState(() => _charConsistencyMode = v);
                                }
                              },
                      ),
                    ),
                    SizedBox(
                      width: 260,
                      child: TextField(
                        controller: _charConsistencyNotesController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Consistency notes',
                          hintText: 'e.g. Keep coat collar up',
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: FilledButton.icon(
                    onPressed: _savingCharacter ? null : _addCharacter,
                    icon: _savingCharacter
                        ? SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: _Palette.inverseInk,
                            ),
                          )
                        : const Icon(Icons.person_add_alt_1_outlined, size: 16),
                    label: Text(
                      _savingCharacter ? 'Adding...' : 'Add Character',
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (_loadingCharacters) ...<Widget>[
            const SizedBox(height: 12),
            LinearProgressIndicator(
              minHeight: 2,
              color: _Palette.ink,
              backgroundColor: _Palette.subtle,
            ),
          ],
          if (_charactersError != null) ...<Widget>[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong, width: 1.2),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    Icons.error_outline,
                    size: 16,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      _charactersError!,
                      style: TextStyle(
                        fontSize: 12,
                        color: _Palette.inkSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 14),
          if (!_loadingCharacters && project.characters.isEmpty)
            Text(
              'No characters added yet.',
              style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
            )
          else
            Column(
              children: <Widget>[
                for (var i = 0; i < project.characters.length; i++) ...<Widget>[
                  _buildCharacterItem(project, project.characters[i]),
                  if (i < project.characters.length - 1)
                    const SizedBox(height: 8),
                ],
              ],
            ),
        ],
      ),
    );
  }

  Widget _buildCharacterItem(StudioProject project, Character character) {
    final isDeleting = _deletingCharacterIds.contains(character.id);
    final isUploadingRef = _uploadingCharacterRefIds.contains(character.id);
    final refFilename = character.referenceImageFilename;
    final refVersion = _characterRefVersions[character.id];
    final traits = character.traitSummary;

    Widget buildInitialBadge() {
      return Container(
        width: 48,
        height: 48,
        decoration: BoxDecoration(
          color: _Palette.ink,
          borderRadius: BorderRadius.circular(4),
        ),
        alignment: Alignment.center,
        child: Text(
          character.name.isEmpty
              ? '?'
              : character.name.substring(0, 1).toUpperCase(),
          style: TextStyle(
            color: _Palette.inverseInk,
            fontWeight: FontWeight.w700,
            fontSize: 16,
          ),
        ),
      );
    }

    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: _Palette.bg,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (refFilename != null)
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: Container(
                width: 48,
                height: 48,
                decoration: BoxDecoration(
                  color: _Palette.subtle,
                  border: Border.all(color: _Palette.borderStrong),
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Image.network(
                  _api.characterReferenceUrl(
                    project.id,
                    refFilename,
                    version: refVersion,
                  ),
                  fit: BoxFit.cover,
                  errorBuilder: (_, _, _) => buildInitialBadge(),
                ),
              ),
            )
          else
            buildInitialBadge(),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    Text(
                      character.name,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                        color: _Palette.ink,
                      ),
                    ),
                    if (character.voicePreset != null)
                      _buildTag(
                        _voiceLabelFor(character.voicePreset!),
                        filled: false,
                      ),
                  ],
                ),
                if (character.description.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 4),
                  Text(
                    character.description,
                    style: TextStyle(
                      fontSize: 12,
                      color: _Palette.inkSecondary,
                    ),
                  ),
                ],
                if (traits.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 4),
                  Text(
                    traits,
                    style: TextStyle(
                      fontSize: 11,
                      fontFamily: 'monospace',
                      color: _Palette.inkMuted,
                    ),
                  ),
                ],
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: <Widget>[
                    OutlinedButton.icon(
                      onPressed: isUploadingRef
                          ? null
                          : () => _uploadCharacterRef(project, character),
                      style: OutlinedButton.styleFrom(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 6,
                        ),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        textStyle: const TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      icon: isUploadingRef
                          ? SizedBox(
                              width: 12,
                              height: 12,
                              child: CircularProgressIndicator(
                                strokeWidth: 1.8,
                                color: _Palette.ink,
                              ),
                            )
                          : const Icon(Icons.upload_outlined, size: 13),
                      label: Text(
                        isUploadingRef
                            ? 'Uploading...'
                            : refFilename == null
                                ? 'Upload Ref'
                                : 'Replace Ref',
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(width: 4),
          IconButton(
            tooltip: 'Edit ${character.name}',
            onPressed: () => _openEditCharacterDialog(project, character),
            icon: const Icon(Icons.edit_outlined, size: 18),
            color: _Palette.inkSecondary,
          ),
          IconButton(
            tooltip: 'Delete ${character.name}',
            onPressed: isDeleting
                ? null
                : () => _deleteCharacter(project, character),
            icon: isDeleting
                ? SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: _Palette.ink,
                    ),
                  )
                : const Icon(Icons.delete_outline, size: 18),
            color: _Palette.inkSecondary,
          ),
        ],
      ),
    );
  }

  Widget _buildStoryboardCard(StudioProject project) {
    final activeFilename = _storyFilenameController.text.trim().isNotEmpty
        ? _storyFilenameController.text.trim()
        : project.latestStoryFilename;
    final canGenerate = !_generatingScenes &&
        (activeFilename != null || project.scenes.isNotEmpty);
    final totalSeconds = project.scenes.fold<int>(
      0,
      (sum, scene) => sum + scene.durationSeconds,
    );
    final syncedTotalSeconds = project.totalEffectiveDurationSeconds;
    final hasDurationDiff = (syncedTotalSeconds - totalSeconds).abs() > 0.2;

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Icon(
                Icons.view_agenda_outlined,
                size: 16,
                color: _Palette.inkSecondary,
              ),
              Text(
                'STORYBOARD SCENES',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: _Palette.inkSecondary,
                ),
              ),
              if (project.scenes.isNotEmpty)
                Text(
                  hasDurationDiff
                      ? '${project.scenes.length} scene${project.scenes.length == 1 ? '' : 's'} · ${totalSeconds}s planned · ${syncedTotalSeconds.toStringAsFixed(1)}s synced'
                      : '${project.scenes.length} scene${project.scenes.length == 1 ? '' : 's'} · ${totalSeconds}s total',
                  style: TextStyle(
                    fontSize: 11,
                    fontFamily: 'monospace',
                    color: _Palette.inkMuted,
                  ),
                ),
              if (_splitProviders[project.id] != null)
                _buildTag(
                  'Split via: ${_splitProviders[project.id]}',
                  filled: false,
                ),
              if (_lastPanelResults[project.id] != null)
                _buildTag(
                  'Panel via: ${_lastPanelResults[project.id]!.providerUsed}',
                  filled: false,
                ),
            ],
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              FilledButton.icon(
                onPressed: canGenerate ? _generateScenes : null,
                icon: _generatingScenes
                    ? SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.inverseInk,
                        ),
                      )
                    : const Icon(Icons.auto_awesome_mosaic_outlined, size: 16),
                label: Text(
                  _generatingScenes ? 'Generating...' : 'Generate Scenes',
                ),
              ),
              OutlinedButton.icon(
                onPressed: _analyzingPanel ? null : _analyzeManhwaPanel,
                icon: _analyzingPanel
                    ? SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.ink,
                        ),
                      )
                    : const Icon(Icons.document_scanner_outlined, size: 16),
                label: Text(
                  _analyzingPanel
                      ? 'Analyzing Panel...'
                      : 'Analyze Manhwa Panel',
                ),
              ),
              OutlinedButton.icon(
                onPressed: () => _openAddOrEditSceneDialog(project),
                icon: const Icon(Icons.add, size: 16),
                label: const Text('Add Scene'),
              ),
              OutlinedButton.icon(
                onPressed: project.scenes.isEmpty
                    ? null
                    : () => _enqueueBatchJob(project, 'generate_keyframes_batch'),
                icon: const Icon(Icons.collections_outlined, size: 15),
                label: const Text('Batch Keyframes'),
              ),
              OutlinedButton.icon(
                onPressed: project.scenes.isEmpty
                    ? null
                    : () => _enqueueBatchJob(project, 'generate_audio_batch'),
                icon: const Icon(Icons.spatial_audio_off_outlined, size: 15),
                label: const Text('Batch Audio'),
              ),
              OutlinedButton.icon(
                onPressed: project.scenes.isEmpty
                    ? null
                    : () => _enqueueBatchJob(project, 'render_scenes_batch'),
                icon: const Icon(Icons.video_library_outlined, size: 15),
                label: const Text('Render All'),
              ),
              FilledButton.icon(
                onPressed: project.scenes.isEmpty
                    ? null
                    : () => _enqueueBatchJob(project, 'render_episode'),
                icon: const Icon(Icons.play_circle_outline, size: 16),
                label: const Text('Build Full Episode'),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  controller: _storyFilenameController,
                  enabled: !_generatingScenes,
                  style: TextStyle(
                    fontSize: 12,
                    fontFamily: 'monospace',
                    color: _Palette.ink,
                  ),
                  decoration: const InputDecoration(
                    labelText: 'Story filename (.txt / .md)',
                    hintText: 'Auto-filled on upload or enter existing filename',
                  ),
                ),
              ),
            ],
          ),
          if (activeFilename == null && project.scenes.isEmpty) ...<Widget>[
            const SizedBox(height: 8),
            Text(
              'Upload a .txt or .md story file above (or enter an already-uploaded filename) to enable Generate Scenes.',
              style: TextStyle(fontSize: 11, color: _Palette.inkMuted),
            ),
          ],
          if (_loadingScenes || _generatingScenes || _analyzingPanel) ...<Widget>[
            const SizedBox(height: 12),
            LinearProgressIndicator(
              minHeight: 2,
              color: _Palette.ink,
              backgroundColor: _Palette.subtle,
            ),
          ],
          if (_lastPanelResults[project.id] != null) ...<Widget>[
            const SizedBox(height: 12),
            Builder(
              builder: (_) {
                final panelResult = _lastPanelResults[project.id]!;
                final detected = panelResult.analysis.detectedCharacters;
                final detectedText = detected.isEmpty
                    ? 'No characters detected'
                    : 'Detected: ${detected.join(', ')}';
                return Container(
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: _Palette.subtle,
                    border: Border.all(color: _Palette.borderStrong),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Icon(
                        Icons.check_rounded,
                        size: 15,
                        color: _Palette.ink,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Wrap(
                              spacing: 8,
                              runSpacing: 4,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: <Widget>[
                                _buildTag(
                                  'Panel via: ${panelResult.providerUsed}',
                                  filled: false,
                                ),
                                Text(
                                  'Scene ${panelResult.scene.sceneNumber}: ${panelResult.analysis.title}',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                    color: _Palette.ink,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 3),
                            Text(
                              detectedText,
                              style: TextStyle(
                                fontSize: 11,
                                fontFamily: 'monospace',
                                color: _Palette.inkSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
          ],
          if (_scenesError != null) ...<Widget>[
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong, width: 1.2),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    Icons.error_outline,
                    size: 16,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      _scenesError!,
                      style: TextStyle(
                        fontSize: 12,
                        color: _Palette.inkSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 16),
          if (!_loadingScenes && project.scenes.isEmpty)
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: _Palette.bg,
                border: Border.all(color: _Palette.border),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                'No scenes generated for this project yet.',
                style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
              ),
            )
          else
            Column(
              children: <Widget>[
                for (var i = 0; i < project.scenes.length; i++) ...<Widget>[
                  _buildSceneCard(project, project.scenes[i]),
                  if (i < project.scenes.length - 1) const SizedBox(height: 12),
                ],
              ],
            ),
        ],
      ),
    );
  }

  Widget _buildSceneCard(StudioProject project, Scene scene) {
    final numberText = scene.sceneNumber.toString().padLeft(2, '0');
    final key = _sceneKey(project.id, scene.sceneNumber);
    final isGeneratingKeyframe = _generatingKeyframeKeys.contains(key);
    final isUploadingKeyframe = _uploadingKeyframeKeys.contains(key);
    final keyframeError = _keyframeErrors[key];
    final keyframeFilename = scene.keyframeFilename;
    final keyframeVersion = _keyframeVersions[key];

    final isGeneratingAudio = _generatingAudioKeys.contains(key);
    final audioOutcome = _audioOutcomes[key];
    final audioError = _audioErrors[key];
    final audioFilename = scene.audioFilename;
    final audioVersion = _audioVersions[key];

    final isRenderingClip = _renderingClipKeys.contains(key);
    final renderOutcome = _renderOutcomes[key];
    final renderError = _renderErrors[key];
    final clipFilename = scene.clipFilename;
    final clipVersion = _clipVersions[key];
    final audioDuration = scene.audioDurationSeconds ?? audioOutcome?.durationSeconds;
    final clipDuration = scene.clipDurationSeconds;
    final displayDuration = (audioDuration != null && audioDuration > scene.durationSeconds + 0.1)
        ? '${scene.durationSeconds}s / ${audioDuration.toStringAsFixed(1)}s audio'
        : clipDuration != null && (clipDuration - scene.durationSeconds).abs() > 0.2
            ? '${clipDuration.toStringAsFixed(1)}s'
            : '${scene.durationSeconds}s';

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _Palette.bg,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Wrap(
                spacing: 8,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: _Palette.ink,
                      borderRadius: BorderRadius.circular(4),
                    ),
                    child: Text(
                      'SCENE $numberText',
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.8,
                        fontFamily: 'monospace',
                        color: _Palette.inverseInk,
                      ),
                    ),
                  ),
                  Text(
                    scene.title,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: _Palette.ink,
                    ),
                  ),
                ],
              ),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  _buildTag(scene.cameraAngle, filled: false),
                  _buildTag(
                    scene.reviewStatus.toUpperCase(),
                    filled: scene.reviewStatus == 'approved',
                  ),
                  IconButton(
                    tooltip: 'Approve Scene ${scene.sceneNumber}',
                    onPressed: () async {
                      try {
                        final updated = await _api.reviewScene(
                          projectId: project.id,
                          sceneNumber: scene.sceneNumber,
                          status: 'approved',
                        );
                        if (!mounted) return;
                        final i = project.scenes.indexWhere(
                          (s) => s.sceneNumber == updated.sceneNumber,
                        );
                        if (i >= 0) {
                          setState(() => project.scenes[i] = updated);
                        }
                      } on ApiException catch (e) {
                        if (mounted) setState(() => _scenesError = e.message);
                      }
                    },
                    icon: const Icon(Icons.check_circle_outline, size: 15),
                    color: _Palette.ink,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
                  ),
                  IconButton(
                    tooltip: 'Reject Scene ${scene.sceneNumber}',
                    onPressed: () async {
                      try {
                        final updated = await _api.reviewScene(
                          projectId: project.id,
                          sceneNumber: scene.sceneNumber,
                          status: 'rejected',
                        );
                        if (!mounted) return;
                        final i = project.scenes.indexWhere(
                          (s) => s.sceneNumber == updated.sceneNumber,
                        );
                        if (i >= 0) {
                          setState(() => project.scenes[i] = updated);
                        }
                      } on ApiException catch (e) {
                        if (mounted) setState(() => _scenesError = e.message);
                      }
                    },
                    icon: const Icon(Icons.cancel_outlined, size: 15),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
                  ),
                  IconButton(
                    tooltip: 'Split Scene ${scene.sceneNumber}',
                    onPressed: () async {
                      try {
                        final updatedList = await _api.splitScene(
                          projectId: project.id,
                          sceneNumber: scene.sceneNumber,
                        );
                        if (!mounted) return;
                        setState(() {
                          project.scenes
                            ..clear()
                            ..addAll(updatedList);
                          if (project.finalVideoPath != null) {
                            project.exportStale = true;
                          }
                        });
                      } on ApiException catch (e) {
                        if (mounted) setState(() => _scenesError = e.message);
                      }
                    },
                    icon: const Icon(Icons.call_split, size: 15),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
                  ),
                  IconButton(
                    tooltip: 'Merge with next scene',
                    onPressed: project.scenes.indexOf(scene) <
                            project.scenes.length - 1
                        ? () async {
                            try {
                              final updatedList = await _api.mergeScenes(
                                projectId: project.id,
                                firstSceneNumber: scene.sceneNumber,
                              );
                              if (!mounted) return;
                              setState(() {
                                project.scenes
                                  ..clear()
                                  ..addAll(updatedList);
                                if (project.finalVideoPath != null) {
                                  project.exportStale = true;
                                }
                              });
                            } on ApiException catch (e) {
                              if (mounted) {
                                setState(() => _scenesError = e.message);
                              }
                            }
                          }
                        : null,
                    icon: const Icon(Icons.merge_type, size: 15),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
                  ),
                  IconButton(
                    tooltip: 'Regenerate description',
                    onPressed: () async {
                      try {
                        final updated = await _api.regenerateScene(
                          projectId: project.id,
                          sceneNumber: scene.sceneNumber,
                          geminiKey: _apiKeys[ApiKeyProvider.gemini],
                          groqKey: _apiKeys[ApiKeyProvider.groq],
                        );
                        if (!mounted) return;
                        final i = project.scenes.indexWhere(
                          (s) => s.sceneNumber == updated.sceneNumber,
                        );
                        if (i >= 0) {
                          setState(() => project.scenes[i] = updated);
                        }
                      } on ApiException catch (e) {
                        if (mounted) setState(() => _scenesError = e.message);
                      }
                    },
                    icon: const Icon(Icons.autorenew, size: 15),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: _Palette.surface,
                      border: Border.all(color: _Palette.border),
                      borderRadius: BorderRadius.circular(4),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        Icon(
                          Icons.schedule_outlined,
                          size: 12,
                          color: _Palette.inkSecondary,
                        ),
                        const SizedBox(width: 4),
                        Text(
                          displayDuration,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w600,
                            fontFamily: 'monospace',
                            color: _Palette.ink,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Move scene up',
                    onPressed: () {
                      final idx = project.scenes.indexOf(scene);
                      if (idx > 0) {
                        _moveScene(project, idx, -1);
                      }
                    },
                    icon: const Icon(Icons.arrow_upward, size: 15),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                  ),
                  IconButton(
                    tooltip: 'Move scene down',
                    onPressed: () {
                      final idx = project.scenes.indexOf(scene);
                      if (idx >= 0 && idx < project.scenes.length - 1) {
                        _moveScene(project, idx, 1);
                      }
                    },
                    icon: const Icon(Icons.arrow_downward, size: 15),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                  ),
                  IconButton(
                    tooltip: 'Edit Scene ${scene.sceneNumber}',
                    onPressed: () =>
                        _openAddOrEditSceneDialog(project, existing: scene),
                    icon: const Icon(Icons.edit_outlined, size: 16),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                  ),
                  IconButton(
                    tooltip: 'Scene ${scene.sceneNumber} VFX',
                    onPressed: () => _openSceneVfxDialog(project, scene),
                    icon: const Icon(Icons.auto_fix_high_outlined, size: 16),
                    color: scene.effects.isNotEmpty
                        ? _Palette.ink
                        : _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                  ),
                  IconButton(
                    tooltip: 'Duplicate Scene ${scene.sceneNumber}',
                    onPressed: () => _duplicateScene(project, scene),
                    icon: const Icon(Icons.copy_all_outlined, size: 16),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                  ),
                  IconButton(
                    tooltip: 'Delete Scene ${scene.sceneNumber}',
                    onPressed: _deletingSceneKeys.contains(key)
                        ? null
                        : () => _confirmAndDeleteScene(project, scene),
                    icon: _deletingSceneKeys.contains(key)
                        ? SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: _Palette.ink,
                            ),
                          )
                        : const Icon(Icons.delete_outline, size: 17),
                    color: _Palette.inkSecondary,
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(minWidth: 30, minHeight: 30),
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            'NARRATION',
            style: TextStyle(
              fontSize: 10,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.0,
              color: _Palette.inkMuted,
            ),
          ),
          const SizedBox(height: 4),
          SelectableText(
            scene.narration,
            style: TextStyle(
              fontSize: 13,
              height: 1.45,
              color: _Palette.ink,
            ),
          ),
          const SizedBox(height: 10),
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: _Palette.surface,
              border: Border.all(color: _Palette.border),
              borderRadius: BorderRadius.circular(4),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'VISUAL PROMPT',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.0,
                    color: _Palette.inkMuted,
                  ),
                ),
                const SizedBox(height: 4),
                SelectableText(
                  scene.visualPrompt,
                  style: TextStyle(
                    fontSize: 12,
                    height: 1.4,
                    fontFamily: 'monospace',
                    color: _Palette.inkSecondary,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              OutlinedButton.icon(
                onPressed: (isGeneratingKeyframe || isUploadingKeyframe)
                    ? null
                    : () => _generateKeyframe(project, scene),
                icon: isGeneratingKeyframe
                    ? SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.ink,
                        ),
                      )
                    : const Icon(Icons.image_outlined, size: 16),
                label: Text(
                  isGeneratingKeyframe
                      ? 'Generating...'
                      : keyframeFilename == null
                          ? 'Generate Keyframe'
                          : 'Regenerate Keyframe',
                ),
              ),
              OutlinedButton.icon(
                onPressed: (isUploadingKeyframe || isGeneratingKeyframe)
                    ? null
                    : () => _uploadKeyframeImage(project, scene),
                icon: isUploadingKeyframe
                    ? SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.ink,
                        ),
                      )
                    : const Icon(Icons.upload_outlined, size: 16),
                label: Text(
                  isUploadingKeyframe ? 'Uploading...' : 'Upload Keyframe',
                ),
              ),
              OutlinedButton.icon(
                onPressed: isGeneratingAudio
                    ? null
                    : () => _generateSceneAudio(project, scene),
                icon: isGeneratingAudio
                    ? SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: _Palette.ink,
                        ),
                      )
                    : const Icon(Icons.graphic_eq_outlined, size: 16),
                label: Text(
                  isGeneratingAudio
                      ? 'Generating Audio...'
                      : audioFilename == null
                          ? 'Generate Audio'
                          : 'Regenerate Audio',
                ),
              ),
              Tooltip(
                message: keyframeFilename == null
                    ? 'Generate or upload a keyframe first before rendering a clip.'
                    : 'Render a 1280×720 24fps MP4 clip with FFmpeg.',
                child: FilledButton.icon(
                  onPressed: (isRenderingClip || keyframeFilename == null)
                      ? null
                      : () => _renderSceneClip(project, scene),
                  icon: isRenderingClip
                      ? SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: _Palette.inverseInk,
                          ),
                        )
                      : const Icon(Icons.movie_creation_outlined, size: 16),
                  label: Text(
                    isRenderingClip
                        ? 'Rendering...'
                        : clipFilename == null
                            ? 'Render Clip'
                            : 'Re-render Clip',
                  ),
                ),
              ),
            ],
          ),
          if (keyframeFilename != null) ...<Widget>[
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                if (scene.keyframeSourceLabel.isNotEmpty)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 5,
                      vertical: 1,
                    ),
                    decoration: BoxDecoration(
                      border: Border.all(color: _Palette.ink),
                      borderRadius: BorderRadius.circular(2),
                    ),
                    child: Text(
                      scene.keyframeSourceLabel,
                      style: TextStyle(
                        fontSize: 9,
                        fontWeight: FontWeight.w700,
                        fontFamily: 'monospace',
                        color: _Palette.ink,
                      ),
                    ),
                  ),
                Text(
                  'Keyframe: ${scene.keyframePath ?? keyframeFilename}',
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 11,
                    fontFamily: 'monospace',
                    color: _Palette.inkMuted,
                  ),
                ),
              ],
            ),
          ],
          if (audioFilename != null) ...<Widget>[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: _Palette.subtle,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                children: <Widget>[
                  Icon(
                    Icons.volume_up_outlined,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Wrap(
                          spacing: 8,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            Text(
                              'Audio ready: $audioFilename'
                              '${audioDuration != null ? ' (${audioDuration.toStringAsFixed(1)}s)' : ''}',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                color: _Palette.ink,
                              ),
                            ),
                            if (audioOutcome != null)
                              _buildTag(
                                'Audio via: ${audioOutcome.provider}',
                                filled: false,
                              ),
                          ],
                        ),
                        if (audioOutcome?.fallbackReason != null) ...<Widget>[
                          const SizedBox(height: 2),
                          Text(
                            'Fallback: ${audioOutcome!.fallbackReason}',
                            style: TextStyle(
                              fontSize: 11,
                              color: _Palette.inkMuted,
                            ),
                          ),
                        ],
                        const SizedBox(height: 2),
                        SelectableText(
                          _api.audioUrl(
                            project.id,
                            audioFilename,
                            version: audioVersion,
                          ),
                          style: TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Open audio preview',
                    onPressed: () => _openLocalPreview(
                      project,
                      scene.audioPath!,
                    ),
                    icon: const Icon(Icons.play_arrow_rounded, size: 16),
                    color: _Palette.ink,
                  ),
                  IconButton(
                    tooltip: 'Copy audio URL',
                    onPressed: () {
                      Clipboard.setData(
                        ClipboardData(
                          text: _api.audioUrl(
                            project.id,
                            audioFilename,
                            version: audioVersion,
                          ),
                        ),
                      );
                    },
                    icon: const Icon(Icons.copy_rounded, size: 15),
                    color: _Palette.ink,
                  ),
                ],
              ),
            ),
          ],
          if (audioError != null) ...<Widget>[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    Icons.error_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      audioError,
                      style: TextStyle(
                        fontSize: 12,
                        color: _Palette.inkSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (clipFilename != null) ...<Widget>[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: _Palette.subtle,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                children: <Widget>[
                  Icon(
                    Icons.check_circle_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Wrap(
                          spacing: 8,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            Text(
                              scene.clipStale
                                  ? 'Previous clip: $clipFilename'
                                  : 'Clip ready: $clipFilename'
                                      '${clipDuration != null ? ' (${clipDuration.toStringAsFixed(1)}s)' : ''}',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                color: _Palette.ink,
                              ),
                            ),
                            if (scene.clipStale)
                              _buildTag('OUTDATED', filled: true),
                          ],
                        ),
                        if (scene.clipStale) ...<Widget>[
                          const SizedBox(height: 2),
                          Text(
                            'Keyframe or audio duration changed — re-render recommended.',
                            style: TextStyle(
                              fontSize: 11,
                              color: _Palette.inkSecondary,
                            ),
                          ),
                        ],
                        const SizedBox(height: 2),
                        SelectableText(
                          _api.clipUrl(
                            project.id,
                            clipFilename,
                            version: clipVersion,
                          ),
                          style: TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Open clip preview',
                    onPressed: () => _openLocalPreview(
                      project,
                      scene.clipPath!,
                    ),
                    icon: const Icon(Icons.play_arrow_rounded, size: 16),
                    color: _Palette.ink,
                  ),
                  IconButton(
                    tooltip: 'Copy clip URL',
                    onPressed: () {
                      Clipboard.setData(
                        ClipboardData(
                          text: _api.clipUrl(
                            project.id,
                            clipFilename,
                            version: clipVersion,
                          ),
                        ),
                      );
                    },
                    icon: const Icon(Icons.copy_rounded, size: 15),
                    color: _Palette.ink,
                  ),
                ],
              ),
            ),
          ],
          if (renderError != null) ...<Widget>[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    Icons.error_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      renderError,
                      style: TextStyle(
                        fontSize: 12,
                        color: _Palette.inkSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (renderOutcome != null) ...<Widget>[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(
                  color: renderOutcome.rendered
                      ? _Palette.borderStrong
                      : _Palette.border,
                ),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    renderOutcome.rendered
                        ? Icons.check_rounded
                        : Icons.info_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Wrap(
                          spacing: 8,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            _buildTag(renderOutcome.status, filled: false),
                            _buildTag(
                              'Render via: ${renderOutcome.provider ?? 'ffmpeg'}',
                              filled: false,
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        SelectableText(
                          renderOutcome.message,
                          style: TextStyle(
                            fontSize: 12,
                            color: _Palette.inkSecondary,
                          ),
                        ),
                        if (renderOutcome.details != null) ...<Widget>[
                          const SizedBox(height: 4),
                          SelectableText(
                            renderOutcome.details!,
                            style: TextStyle(
                              fontSize: 11,
                              fontFamily: 'monospace',
                              color: _Palette.inkMuted,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (keyframeError != null) ...<Widget>[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong),
                borderRadius: BorderRadius.circular(4),
              ),
              child: SelectableText(
                keyframeError,
                style: TextStyle(
                  fontSize: 12,
                  color: _Palette.inkSecondary,
                ),
              ),
            ),
          ],
          if (keyframeFilename != null) ...<Widget>[
            const SizedBox(height: 12),
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: AspectRatio(
                aspectRatio: 16 / 9,
                child: Container(
                  decoration: BoxDecoration(
                    color: _Palette.ink,
                    border: Border.all(color: _Palette.borderStrong),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: scene.isSvgKeyframe
                      ? SvgPicture.network(
                          _api.keyframeUrl(
                            project.id,
                            keyframeFilename,
                            version: keyframeVersion,
                          ),
                          fit: BoxFit.contain,
                          placeholderBuilder: (_) => Center(
                            child: SizedBox(
                              width: 22,
                              height: 22,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: _Palette.inverseInk,
                              ),
                            ),
                          ),
                          errorBuilder: (_, error, _) => Center(
                            child: Padding(
                              padding: const EdgeInsets.all(16),
                              child: Text(
                                'Unable to preview keyframe SVG.\n$error',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  fontSize: 12,
                                  fontFamily: 'monospace',
                                  color: _Palette.inverseInk,
                                ),
                              ),
                            ),
                          ),
                        )
                      : Image.network(
                          _api.keyframeUrl(
                            project.id,
                            keyframeFilename,
                            version: keyframeVersion,
                          ),
                          fit: BoxFit.contain,
                          loadingBuilder: (context, child, loadingProgress) {
                            if (loadingProgress == null) {
                              return child;
                            }
                            return Center(
                              child: SizedBox(
                                width: 22,
                                height: 22,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: _Palette.inverseInk,
                                ),
                              ),
                            );
                          },
                          errorBuilder: (_, error, _) => Center(
                            child: Padding(
                              padding: const EdgeInsets.all(16),
                              child: Text(
                                'Unable to preview keyframe image.\n$error',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  fontSize: 12,
                                  fontFamily: 'monospace',
                                  color: _Palette.inverseInk,
                                ),
                              ),
                            ),
                          ),
                        ),
                ),
              ),
            ),
          ],
          if (scene.id != null) ...<Widget>[
            SceneCharactersSection(
              api: _api,
              projectId: project.id,
              sceneId: scene.id!,
              projectCharacters: project.characters,
              surfaceColor: _Palette.surface,
              subtleColor: _Palette.subtle,
              borderColor: _Palette.border,
              inkColor: _Palette.ink,
              secondaryColor: _Palette.inkSecondary,
              mutedColor: _Palette.inkMuted,
              onChanged: () {
                _fetchProjectScenes(project.id);
              },
            ),
            VideoPreparePanel(
              api: _api,
              projectId: project.id,
              sceneId: scene.id!,
              sceneNumber: scene.sceneNumber,
              defaultDurationSeconds: scene.effectiveDurationSeconds,
              surfaceColor: _Palette.surface,
              subtleColor: _Palette.subtle,
              borderColor: _Palette.border,
              inkColor: _Palette.ink,
              secondaryColor: _Palette.inkSecondary,
              mutedColor: _Palette.inkMuted,
              onRenderLocal: () => _renderSceneClip(project, scene),
              onPreviewStaged: (info) {
                final name = info.filename;
                if (name != null && name.isNotEmpty) {
                  _openLocalPreview(
                    project,
                    'storage/projects/${project.id}/clips/.staging/$name',
                  );
                }
              },
              onStagedClipChanged: () {
                _fetchProjectScenes(project.id);
                _fetchReadiness(project.id);
              },
              runwayApiKey: _apiKeys[ApiKeyProvider.runway],
            ),
          ],
          ShotsSection(
            api: _api,
            projectId: project.id,
            sceneNumber: scene.sceneNumber,
            surfaceColor: _Palette.surface,
            subtleColor: _Palette.subtle,
            borderColor: _Palette.border,
            inkColor: _Palette.ink,
            secondaryColor: _Palette.inkSecondary,
            mutedColor: _Palette.inkMuted,
            onChanged: () {
              _fetchProjectScenes(project.id);
              _fetchReadiness(project.id);
            },
          ),
        ],
      ),
    );
  }

  Widget _buildOfflineBanner(HealthStatus health) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.borderStrong, width: 1.2),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(Icons.error_outline, size: 18, color: _Palette.ink),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'Backend is offline',
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: _Palette.ink,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  health.errorMessage ??
                      'Could not connect to ${_api.baseUrl}/health.',
                  style: TextStyle(
                    fontSize: 12,
                    color: _Palette.inkSecondary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  'Last checked at ${formatClockTime(health.checkedAt)}',
                  style: TextStyle(
                    fontSize: 11,
                    color: _Palette.inkMuted,
                    fontFamily: 'monospace',
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          OutlinedButton(
            onPressed: _checkingHealth ? null : _checkBackendHealth,
            child: const Text('Retry'),
          ),
        ],
      ),
    );
  }

  Widget _buildEmptyWorkspace() {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 72, horizontal: 32),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: <Widget>[
          Icon(Icons.folder_outlined, size: 36, color: _Palette.inkMuted),
          SizedBox(height: 14),
          Text(
            'No project selected',
            style: TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w600,
              color: _Palette.ink,
            ),
          ),
          SizedBox(height: 6),
          Text(
            'Create a local project on the left to generate a URL-safe project ID and upload story or comic files.',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 13,
              color: _Palette.inkSecondary,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildProjectHeaderCard(StudioProject project) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  project.title,
                  style: TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                    color: _Palette.ink,
                    letterSpacing: -0.3,
                  ),
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 8,
                        vertical: 4,
                      ),
                      decoration: BoxDecoration(
                        color: _Palette.subtle,
                        borderRadius: BorderRadius.circular(4),
                        border: Border.all(color: _Palette.border),
                      ),
                      child: Text(
                        'project_id: ${project.id}',
                        style: TextStyle(
                          fontSize: 12,
                          fontFamily: 'monospace',
                          color: _Palette.ink,
                        ),
                      ),
                    ),
                    _buildTag(project.styleTag, filled: false),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          Text(
            'Created ${formatClockTime(project.createdAt)}',
            style: TextStyle(
              fontSize: 11,
              fontFamily: 'monospace',
              color: _Palette.inkMuted,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildUploadCard(StudioProject project) {
    final file = _selectedFile;
    final endpointText = '${_api.baseUrl}/projects/${project.id}/upload';

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            'UPLOAD SOURCE FILE',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.2,
              color: _Palette.inkSecondary,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            'Stories (.txt, .md) or comic pages (.png, .jpg, .jpeg, .pdf)  →  POST $endpointText',
            style: TextStyle(
              fontSize: 12,
              color: _Palette.inkMuted,
            ),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: <Widget>[
              ChoiceChip(
                label: const Text('Upload File'),
                selected: !_pasteStoryMode,
                onSelected: _isUploading
                    ? null
                    : (_) => setState(() => _pasteStoryMode = false),
              ),
              ChoiceChip(
                label: const Text('Paste Story'),
                selected: _pasteStoryMode,
                onSelected: _isUploading
                    ? null
                    : (_) => setState(() => _pasteStoryMode = true),
              ),
            ],
          ),
          const SizedBox(height: 12),
          if (_pasteStoryMode)
            PasteStoryEditor(
              api: _api,
              projectId: project.id,
              filenameController: _pasteStoryFilenameController,
              textController: _pasteStoryTextController,
              isUploading: _isUploading,
              bgColor: _Palette.bg,
              surfaceColor: _Palette.surface,
              borderColor: _Palette.border,
              inkColor: _Palette.ink,
              secondaryColor: _Palette.inkSecondary,
              mutedColor: _Palette.inkMuted,
              onUploadStarted: () {
                setState(() {
                  _isUploading = true;
                  _uploadError = null;
                  _lastUploadResult = null;
                });
              },
              onUploadSuccess: (result) {
                setState(() {
                  project.uploads.insert(0, result);
                  if (isStoryFilename(result.filename)) {
                    _storyFilenameController.text = result.filename;
                  }
                  _lastUploadResult = result;
                  _isUploading = false;
                });
                _fetchReadiness(project.id);
              },
              onUploadError: (message) {
                setState(() {
                  _uploadError = message;
                  _isUploading = false;
                });
              },
            )
          else
            Container(
              padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: _Palette.bg,
              border: Border.all(color: _Palette.border),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Row(
              children: <Widget>[
                Icon(
                  Icons.upload_file_outlined,
                  size: 22,
                  color: _Palette.ink,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: file == null
                      ? Text(
                          'No file selected.',
                          style: TextStyle(
                            fontSize: 13,
                            color: _Palette.inkSecondary,
                          ),
                        )
                      : Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              file.name,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: _Palette.ink,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              '${(file.extension ?? 'file').toUpperCase()}'
                              '${_selectedFileSize != null ? '  ·  ${formatBytes(_selectedFileSize!)}' : ''}',
                              style: TextStyle(
                                fontSize: 11,
                                fontFamily: 'monospace',
                                color: _Palette.inkMuted,
                              ),
                            ),
                          ],
                        ),
                ),
                const SizedBox(width: 12),
                OutlinedButton(
                  onPressed: _isUploading ? null : _pickFile,
                  child: Text(file == null ? 'Choose File' : 'Change'),
                ),
                const SizedBox(width: 8),
                FilledButton(
                  onPressed: (file == null || _isUploading)
                      ? null
                      : _uploadSelectedFile,
                  child: Text(_isUploading ? 'Uploading...' : 'Upload'),
                ),
              ],
            ),
          ),
          if (_isUploading) ...<Widget>[
            const SizedBox(height: 12),
            LinearProgressIndicator(
              minHeight: 2,
              color: _Palette.ink,
              backgroundColor: _Palette.subtle,
            ),
          ],
          if (_uploadError != null) ...<Widget>[
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: _Palette.surface,
                border: Border.all(color: _Palette.borderStrong, width: 1.2),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    Icons.close_rounded,
                    size: 16,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Upload failed',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: _Palette.ink,
                          ),
                        ),
                        const SizedBox(height: 2),
                        SelectableText(
                          _uploadError!,
                          style: TextStyle(
                            fontSize: 12,
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (_lastUploadResult != null) ...<Widget>[
            const SizedBox(height: 14),
            _buildUploadSuccessBox(_lastUploadResult!),
          ],
        ],
      ),
    );
  }

  Widget _buildUploadSuccessBox(UploadResult result) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: _Palette.subtle,
        border: Border.all(color: _Palette.borderStrong),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.check_rounded, size: 16, color: _Palette.ink),
              SizedBox(width: 6),
              Text(
                'Upload complete — Backend response',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: _Palette.ink,
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          _buildKeyValue('project_id', result.projectId),
          _buildKeyValue('filename', result.filename),
          _buildKeyValue('path', result.path),
          _buildKeyValue(
            'size_bytes',
            '${result.sizeBytes} (${formatBytes(result.sizeBytes)})',
          ),
        ],
      ),
    );
  }

  Widget _buildKeyValue(String key, String value) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          SizedBox(
            width: 100,
            child: Text(
              key,
              style: TextStyle(
                fontSize: 12,
                fontFamily: 'monospace',
                color: _Palette.inkMuted,
              ),
            ),
          ),
          Expanded(
            child: SelectableText(
              value,
              style: TextStyle(
                fontSize: 12,
                fontFamily: 'monospace',
                color: _Palette.ink,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildUploadsHistoryCard(StudioProject project) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: _Palette.surface,
        border: Border.all(color: _Palette.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Text(
                'UPLOADED FILES',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: _Palette.inkSecondary,
                ),
              ),
              const Spacer(),
              Text(
                '${project.uploads.length}',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  fontFamily: 'monospace',
                  color: _Palette.inkMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          if (project.uploads.isEmpty)
            Text(
              'No files uploaded to this project yet.',
              style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: project.uploads.length,
              separatorBuilder: (_, _) => Divider(
                height: 16,
                thickness: 1,
                color: _Palette.border,
              ),
              itemBuilder: (_, index) {
                final item = project.uploads[index];
                return Row(
                  children: <Widget>[
                    Icon(
                      Icons.description_outlined,
                      size: 18,
                      color: _Palette.inkSecondary,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            item.filename,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w600,
                              color: _Palette.ink,
                            ),
                          ),
                          Text(
                            item.path,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 11,
                              fontFamily: 'monospace',
                              color: _Palette.inkMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 12),
                    Text(
                      formatBytes(item.sizeBytes),
                      style: TextStyle(
                        fontSize: 12,
                        fontFamily: 'monospace',
                        color: _Palette.inkSecondary,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Text(
                      formatClockTime(item.uploadedAt),
                      style: TextStyle(
                        fontSize: 11,
                        fontFamily: 'monospace',
                        color: _Palette.inkMuted,
                      ),
                    ),
                  ],
                );
              },
            ),
        ],
      ),
    );
  }

  Widget _buildTag(
    String label, {
    required bool filled,
    bool inverted = false,
  }) {
    final bg = inverted
        ? _Palette.inverseInk
        : filled
            ? _Palette.ink
            : _Palette.subtle;
    final fg = inverted
        ? _Palette.ink
        : filled
            ? _Palette.inverseInk
            : _Palette.ink;
    final border = inverted ? _Palette.inverseInk : _Palette.border;

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        border: Border.all(color: border),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Text(
        label.toUpperCase(),
        style: TextStyle(
          fontSize: 10,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.8,
          color: fg,
        ),
      ),
    );
  }
}
