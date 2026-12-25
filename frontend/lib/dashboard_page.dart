import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'api_client.dart';
import 'models.dart';
import 'services/api_key_storage.dart';

class _Palette {
  static const Color bg = Color(0xFFF7F7F7);
  static const Color surface = Color(0xFFFFFFFF);
  static const Color subtle = Color(0xFFF0F0F0);
  static const Color border = Color(0xFFE0E0E0);
  static const Color borderStrong = Color(0xFF1A1A1A);
  static const Color ink = Color(0xFF0A0A0A);
  static const Color inkSecondary = Color(0xFF595959);
  static const Color inkMuted = Color(0xFF8C8C8C);
  static const Color inverseInk = Color(0xFFFFFFFF);
}

class DashboardPage extends StatefulWidget {
  const DashboardPage({super.key, this.apiClient, this.apiKeyStorage});

  final StudioApiClient? apiClient;
  final ApiKeyStorage? apiKeyStorage;

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  late final StudioApiClient _api;
  late final bool _ownsApiClient;
  late final ApiKeyStorage _keyStorage;
  final TextEditingController _titleController = TextEditingController();
  final TextEditingController _storyFilenameController =
      TextEditingController();
  final TextEditingController _charNameController = TextEditingController();
  final TextEditingController _charDescController = TextEditingController();
  final TextEditingController _charVoiceController = TextEditingController();

  final Map<ApiKeyProvider, TextEditingController> _keyControllers =
      <ApiKeyProvider, TextEditingController>{
    for (final provider in ApiKeyProvider.values)
      provider: TextEditingController(),
  };
  final Map<ApiKeyProvider, bool> _keyVisible = <ApiKeyProvider, bool>{
    for (final provider in ApiKeyProvider.values) provider: false,
  };
  bool _loadingKeys = true;
  bool _savingKeys = false;
  String? _keysFeedback;
  String? _keysError;
  Timer? _keysFeedbackTimer;

  final List<StudioProject> _projects = <StudioProject>[];
  String? _selectedProjectId;
  bool _loadingProjects = false;
  bool _creatingProject = false;
  String? _projectsLoadError;

  bool _loadingScenes = false;
  bool _generatingScenes = false;
  String? _scenesError;
  final Map<String, String> _splitProviders = <String, String>{};

  bool _loadingCharacters = false;
  bool _savingCharacter = false;
  final Set<int> _deletingCharacterIds = <int>{};
  String? _charactersError;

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

  final Set<String> _exportingProjectIds = <String>{};
  final Map<String, ExportInfo> _exportOutcomes = <String, ExportInfo>{};
  final Map<String, String> _exportErrors = <String, String>{};
  final Map<String, int> _exportVersions = <String, int>{};

  bool? _ffmpegAvailable;

  HealthStatus? _health;
  bool _checkingHealth = false;

  PlatformFile? _selectedFile;
  int? _selectedFileSize;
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
    for (final controller in _keyControllers.values) {
      controller.addListener(() => setState(() {}));
    }
    _checkBackendHealth();
    _loadApiKeys();
  }

  @override
  void dispose() {
    _keysFeedbackTimer?.cancel();
    _titleController.dispose();
    _storyFilenameController.dispose();
    _charNameController.dispose();
    _charDescController.dispose();
    _charVoiceController.dispose();
    for (final controller in _keyControllers.values) {
      controller.dispose();
    }
    if (_ownsApiClient) {
      _api.dispose();
    }
    super.dispose();
  }

  String _sceneKey(String projectId, int sceneNumber) =>
      '$projectId::$sceneNumber';

  void _showKeysFeedback(String message) {
    _keysFeedbackTimer?.cancel();
    setState(() {
      _keysFeedback = message;
      _keysError = null;
    });
    _keysFeedbackTimer = Timer(const Duration(seconds: 3), () {
      if (!mounted) {
        return;
      }
      setState(() {
        _keysFeedback = null;
      });
    });
  }

  Future<void> _loadApiKeys() async {
    try {
      final stored = await _keyStorage.loadAll();
      if (!mounted) {
        return;
      }
      setState(() {
        for (final provider in ApiKeyProvider.values) {
          _keyControllers[provider]!.text = stored[provider] ?? '';
        }
        _loadingKeys = false;
        _keysError = null;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _loadingKeys = false;
        _keysError = 'Unable to load saved keys from secure storage.';
      });
    }
  }

  Future<void> _saveApiKeys() async {
    if (_savingKeys) {
      return;
    }
    setState(() {
      _savingKeys = true;
      _keysError = null;
      _keysFeedback = null;
    });
    try {
      final values = <ApiKeyProvider, String>{
        for (final provider in ApiKeyProvider.values)
          provider: _keyControllers[provider]!.text,
      };
      await _keyStorage.saveAll(values);
      if (!mounted) {
        return;
      }
      setState(() {
        _savingKeys = false;
      });
      _showKeysFeedback('Keys saved locally.');
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _savingKeys = false;
        _keysError = 'Unable to save keys to secure storage.';
      });
    }
  }

  Future<void> _clearApiKey(ApiKeyProvider provider) async {
    if (_savingKeys) {
      return;
    }
    setState(() {
      _savingKeys = true;
      _keysError = null;
      _keysFeedback = null;
    });
    try {
      await _keyStorage.clearKey(provider);
      if (!mounted) {
        return;
      }
      _keyControllers[provider]!.clear();
      setState(() {
        _keyVisible[provider] = false;
        _savingKeys = false;
      });
      _showKeysFeedback('${provider.label} cleared.');
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _savingKeys = false;
        _keysError = 'Unable to clear ${provider.label}.';
      });
    }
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
        _loadProjects(),
      ]);
    } else if (_projects.isEmpty) {
      await _loadProjects();
    }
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

  Future<void> _renderSceneClip(StudioProject project, Scene scene) async {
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
        runwayKey: _keyControllers[ApiKeyProvider.runway]?.text,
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
    setState(() {
      _selectedProjectId = project.id;
      _lastUploadResult = null;
      _uploadError = null;
      _scenesError = null;
      _charactersError = null;
      _storyFilenameController.text = project.latestStoryFilename ?? '';
    });
    await Future.wait<void>(<Future<void>>[
      _fetchProjectScenes(project.id),
      _fetchProjectCharacters(project.id),
    ]);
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
    final voicePreset = _charVoiceController.text.trim();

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
        elevenLabsKey: _keyControllers[ApiKeyProvider.elevenLabs]?.text,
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

    setState(() {
      _generatingScenes = true;
      _scenesError = null;
    });

    try {
      final result = await _api.splitStoryIntoScenes(
        projectId: project.id,
        filename: filename,
        geminiKey: _keyControllers[ApiKeyProvider.gemini]?.text,
        groqKey: _keyControllers[ApiKeyProvider.groq]?.text,
      );
      if (!mounted) {
        return;
      }

      project.scenes
        ..clear()
        ..addAll(result.scenes);
      project.lastSplitFilename = result.filename;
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
    return Scaffold(
      backgroundColor: _Palette.bg,
      body: Column(
        children: <Widget>[
          _buildTopBar(),
          const Divider(height: 1, thickness: 1, color: _Palette.border),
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
                      const VerticalDivider(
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
            width: 28,
            height: 28,
            decoration: BoxDecoration(
              color: _Palette.ink,
              borderRadius: BorderRadius.circular(4),
            ),
            alignment: Alignment.center,
            child: const Text(
              'S',
              style: TextStyle(
                color: _Palette.inverseInk,
                fontWeight: FontWeight.w700,
                fontSize: 15,
              ),
            ),
          ),
          const SizedBox(width: 12),
          const Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'STORY TO VIDEO STUDIO',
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
                    style: const TextStyle(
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
                    style: const TextStyle(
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
                    style: const TextStyle(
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
                ? const SizedBox(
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
          const Text(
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
              const Text(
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
              const Text(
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
              const Text(
                '(fixed)',
                style: TextStyle(fontSize: 11, color: _Palette.inkMuted),
              ),
            ],
          ),
          const SizedBox(height: 14),
          FilledButton.icon(
            onPressed: _creatingProject ? null : _createProject,
            icon: _creatingProject
                ? const SizedBox(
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
        const Text(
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
          const SizedBox(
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
            style: const TextStyle(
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
              style: const TextStyle(fontSize: 12, color: _Palette.inkMuted),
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
                      ? const Color(0xFFBDBDBD)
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
                          ? const Color(0xFFD9D9D9)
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
          const SizedBox(height: 20),
          _buildUploadCard(project),
          const SizedBox(height: 20),
          _buildCharacterSheetCard(project),
          const SizedBox(height: 20),
          _buildExportCard(project),
          const SizedBox(height: 20),
          _buildStoryboardCard(project),
          const SizedBox(height: 20),
          _buildUploadsHistoryCard(project),
        ],
        const SizedBox(height: 20),
        _buildApiKeysSettingsCard(),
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
              const Icon(
                Icons.movie_outlined,
                size: 16,
                color: _Palette.inkSecondary,
              ),
              const SizedBox(width: 8),
              const Text(
                'EXPORT FINAL VIDEO',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: _Palette.inkSecondary,
                ),
              ),
              const SizedBox(width: 10),
              Text(
                '$renderedClipsCount / ${project.scenes.length} clip${project.scenes.length == 1 ? '' : 's'} ready',
                style: const TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: _Palette.inkMuted,
                ),
              ),
              const Spacer(),
              FilledButton.icon(
                onPressed: isExporting ? null : () => _exportFinalVideo(project),
                icon: isExporting
                    ? const SizedBox(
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
          const Text(
            'Concatenates all rendered MP4 scene clips (with narration audio when present) into exports/final.mp4.',
            style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
          ),
          if (isExporting) ...<Widget>[
            const SizedBox(height: 12),
            const LinearProgressIndicator(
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
                  const Icon(
                    Icons.error_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      exportError,
                      style: const TextStyle(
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
                                '${exportOutcome.scenesIncluded} scene${exportOutcome.scenesIncluded == 1 ? '' : 's'} · ${formatBytes(exportOutcome.sizeBytes)}',
                                style: const TextStyle(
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
                          style: const TextStyle(
                            fontSize: 12,
                            color: _Palette.inkSecondary,
                          ),
                        ),
                        if (exportOutcome.details != null) ...<Widget>[
                          const SizedBox(height: 4),
                          SelectableText(
                            exportOutcome.details!,
                            style: const TextStyle(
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
                  const Icon(
                    Icons.check_circle_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Final video ready: $finalFilename',
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: _Palette.ink,
                          ),
                        ),
                        const SizedBox(height: 2),
                        SelectableText(
                          _api.exportUrl(
                            project.id,
                            finalFilename,
                            version: exportVersion,
                          ),
                          style: const TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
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
              const Icon(
                Icons.badge_outlined,
                size: 16,
                color: _Palette.inkSecondary,
              ),
              const SizedBox(width: 8),
              const Text(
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
                style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  fontFamily: 'monospace',
                  color: _Palette.inkMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          const Text(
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
                Row(
                  children: <Widget>[
                    Expanded(
                      flex: 2,
                      child: TextField(
                        controller: _charNameController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Character name',
                          hintText: 'e.g. Akira',
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      flex: 2,
                      child: TextField(
                        controller: _charVoiceController,
                        enabled: !_savingCharacter,
                        decoration: const InputDecoration(
                          labelText: 'Voice preset (optional)',
                          hintText: 'e.g. calm_tenor',
                        ),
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
                const SizedBox(height: 12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: FilledButton.icon(
                    onPressed: _savingCharacter ? null : _addCharacter,
                    icon: _savingCharacter
                        ? const SizedBox(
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
            const LinearProgressIndicator(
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
                  const Icon(
                    Icons.error_outline,
                    size: 16,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      _charactersError!,
                      style: const TextStyle(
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
            const Text(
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
          Container(
            width: 32,
            height: 32,
            decoration: BoxDecoration(
              color: _Palette.ink,
              borderRadius: BorderRadius.circular(4),
            ),
            alignment: Alignment.center,
            child: Text(
              character.name.isEmpty
                  ? '?'
                  : character.name.substring(0, 1).toUpperCase(),
              style: const TextStyle(
                color: _Palette.inverseInk,
                fontWeight: FontWeight.w700,
                fontSize: 13,
              ),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Flexible(
                      child: Text(
                        character.name,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.w700,
                          color: _Palette.ink,
                        ),
                      ),
                    ),
                    if (character.voicePreset != null) ...<Widget>[
                      const SizedBox(width: 8),
                      _buildTag(character.voicePreset!, filled: false),
                    ],
                  ],
                ),
                if (character.description.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 4),
                  Text(
                    character.description,
                    style: const TextStyle(
                      fontSize: 12,
                      color: _Palette.inkSecondary,
                    ),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(width: 8),
          IconButton(
            tooltip: 'Delete ${character.name}',
            onPressed: isDeleting
                ? null
                : () => _deleteCharacter(project, character),
            icon: isDeleting
                ? const SizedBox(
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
              const Icon(
                Icons.view_agenda_outlined,
                size: 16,
                color: _Palette.inkSecondary,
              ),
              const SizedBox(width: 8),
              const Text(
                'STORYBOARD SCENES',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: _Palette.inkSecondary,
                ),
              ),
              const SizedBox(width: 10),
              if (project.scenes.isNotEmpty)
                Text(
                  '${project.scenes.length} scene${project.scenes.length == 1 ? '' : 's'} · ${totalSeconds}s total',
                  style: const TextStyle(
                    fontSize: 11,
                    fontFamily: 'monospace',
                    color: _Palette.inkMuted,
                  ),
                ),
              if (_splitProviders[project.id] != null) ...<Widget>[
                const SizedBox(width: 8),
                _buildTag(
                  'Split via: ${_splitProviders[project.id]}',
                  filled: false,
                ),
              ],
              const Spacer(),
              FilledButton.icon(
                onPressed: canGenerate ? _generateScenes : null,
                icon: _generatingScenes
                    ? const SizedBox(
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
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  controller: _storyFilenameController,
                  enabled: !_generatingScenes,
                  style: const TextStyle(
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
            const Text(
              'Upload a .txt or .md story file above (or enter an already-uploaded filename) to enable Generate Scenes.',
              style: TextStyle(fontSize: 11, color: _Palette.inkMuted),
            ),
          ],
          if (_loadingScenes || _generatingScenes) ...<Widget>[
            const SizedBox(height: 12),
            const LinearProgressIndicator(
              minHeight: 2,
              color: _Palette.ink,
              backgroundColor: _Palette.subtle,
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
                  const Icon(
                    Icons.error_outline,
                    size: 16,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      _scenesError!,
                      style: const TextStyle(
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
              child: const Text(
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
          Row(
            children: <Widget>[
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: _Palette.ink,
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Text(
                  'SCENE $numberText',
                  style: const TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.8,
                    fontFamily: 'monospace',
                    color: _Palette.inverseInk,
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  scene.title,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                    color: _Palette.ink,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              _buildTag(scene.cameraAngle, filled: false),
              const SizedBox(width: 8),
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
                    const Icon(
                      Icons.schedule_outlined,
                      size: 12,
                      color: _Palette.inkSecondary,
                    ),
                    const SizedBox(width: 4),
                    Text(
                      '${scene.durationSeconds}s',
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                        fontFamily: 'monospace',
                        color: _Palette.ink,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          const Text(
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
            style: const TextStyle(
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
                const Text(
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
                  style: const TextStyle(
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
                    ? const SizedBox(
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
                    ? const SizedBox(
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
                    ? const SizedBox(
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
                      ? const SizedBox(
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
            Text(
              'Keyframe: ${scene.keyframePath ?? keyframeFilename}',
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: 11,
                fontFamily: 'monospace',
                color: _Palette.inkMuted,
              ),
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
                  const Icon(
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
                              '${audioOutcome?.durationSeconds != null ? ' (${audioOutcome!.durationSeconds!.toStringAsFixed(1)}s)' : ''}',
                              style: const TextStyle(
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
                        const SizedBox(height: 2),
                        SelectableText(
                          _api.audioUrl(
                            project.id,
                            audioFilename,
                            version: audioVersion,
                          ),
                          style: const TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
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
                  const Icon(
                    Icons.error_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      audioError,
                      style: const TextStyle(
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
                  const Icon(
                    Icons.check_circle_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Clip ready: $clipFilename',
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: _Palette.ink,
                          ),
                        ),
                        const SizedBox(height: 2),
                        SelectableText(
                          _api.clipUrl(project.id, clipFilename),
                          style: const TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: _Palette.inkSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Copy clip URL',
                    onPressed: () {
                      Clipboard.setData(
                        ClipboardData(
                          text: _api.clipUrl(project.id, clipFilename),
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
                  const Icon(
                    Icons.error_outline,
                    size: 15,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      renderError,
                      style: const TextStyle(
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
                          style: const TextStyle(
                            fontSize: 12,
                            color: _Palette.inkSecondary,
                          ),
                        ),
                        if (renderOutcome.details != null) ...<Widget>[
                          const SizedBox(height: 4),
                          SelectableText(
                            renderOutcome.details!,
                            style: const TextStyle(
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
                style: const TextStyle(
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
                          placeholderBuilder: (_) => const Center(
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
                                style: const TextStyle(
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
                            return const Center(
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
                                style: const TextStyle(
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
        ],
      ),
    );
  }

  Widget _buildApiKeysSettingsCard() {
    final configuredCount = _keyControllers.values
        .where((controller) => controller.text.trim().isNotEmpty)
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
          Row(
            children: <Widget>[
              const Icon(
                Icons.key_outlined,
                size: 16,
                color: _Palette.inkSecondary,
              ),
              const SizedBox(width: 8),
              const Text(
                'SETTINGS — API KEYS (OPTIONAL)',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: _Palette.inkSecondary,
                ),
              ),
              const Spacer(),
              Text(
                '$configuredCount / ${ApiKeyProvider.values.length} set',
                style: const TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: _Palette.inkMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          const Text(
            'Leave empty to stay in Free / Mock mode.',
            style: TextStyle(
              fontSize: 12,
              color: _Palette.inkMuted,
            ),
          ),
          const SizedBox(height: 6),
          Builder(
            builder: (_) {
              final activeNames = <String>[
                if ((_keyControllers[ApiKeyProvider.gemini]?.text.trim() ?? '')
                    .isNotEmpty)
                  'Gemini',
                if ((_keyControllers[ApiKeyProvider.groq]?.text.trim() ?? '')
                    .isNotEmpty)
                  'Groq',
                if ((_keyControllers[ApiKeyProvider.runway]?.text.trim() ?? '')
                    .isNotEmpty)
                  'Runway',
                if ((_keyControllers[ApiKeyProvider.elevenLabs]?.text.trim() ??
                        '')
                    .isNotEmpty)
                  'ElevenLabs',
              ];
              final statusText = activeNames.isEmpty
                  ? 'Running in Free / Mock mode'
                  : 'Active AI keys: ${activeNames.join(', ')}';
              return Text(
                statusText,
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  fontWeight: FontWeight.w600,
                  color: activeNames.isEmpty
                      ? _Palette.inkMuted
                      : _Palette.ink,
                ),
              );
            },
          ),
          const SizedBox(height: 16),
          if (_loadingKeys)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 12),
              child: LinearProgressIndicator(
                minHeight: 2,
                color: _Palette.ink,
                backgroundColor: _Palette.subtle,
              ),
            )
          else ...<Widget>[
            for (var i = 0; i < ApiKeyProvider.values.length; i++) ...<Widget>[
              _buildApiKeyRow(ApiKeyProvider.values[i]),
              if (i < ApiKeyProvider.values.length - 1)
                const SizedBox(height: 10),
            ],
            const SizedBox(height: 16),
            Row(
              children: <Widget>[
                FilledButton.icon(
                  onPressed: _savingKeys ? null : _saveApiKeys,
                  icon: _savingKeys
                      ? const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: _Palette.inverseInk,
                          ),
                        )
                      : const Icon(Icons.save_outlined, size: 16),
                  label: Text(_savingKeys ? 'Saving...' : 'Save Keys'),
                ),
                const SizedBox(width: 12),
                if (_keysFeedback != null)
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      const Icon(
                        Icons.check_rounded,
                        size: 15,
                        color: _Palette.ink,
                      ),
                      const SizedBox(width: 4),
                      Text(
                        _keysFeedback!,
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                          color: _Palette.ink,
                        ),
                      ),
                    ],
                  )
                else if (_keysError != null)
                  Expanded(
                    child: Text(
                      _keysError!,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: _Palette.ink,
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildApiKeyRow(ApiKeyProvider provider) {
    final controller = _keyControllers[provider]!;
    final isVisible = _keyVisible[provider] ?? false;
    final hasValue = controller.text.isNotEmpty;

    return Row(
      children: <Widget>[
        SizedBox(
          width: 148,
          child: Text(
            provider.label,
            style: const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: _Palette.ink,
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: TextField(
            controller: controller,
            obscureText: !isVisible,
            enableSuggestions: false,
            autocorrect: false,
            enabled: !_savingKeys,
            style: const TextStyle(
              fontSize: 12,
              fontFamily: 'monospace',
              color: _Palette.ink,
            ),
            decoration: InputDecoration(
              hintText: 'Not configured',
              suffixIcon: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  IconButton(
                    tooltip: isVisible ? 'Hide key' : 'Show key',
                    onPressed: () {
                      setState(() {
                        _keyVisible[provider] = !isVisible;
                      });
                    },
                    icon: Icon(
                      isVisible
                          ? Icons.visibility_off_outlined
                          : Icons.visibility_outlined,
                      size: 16,
                      color: _Palette.inkSecondary,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Clear ${provider.label}',
                    onPressed:
                        (!hasValue || _savingKeys) ? null : () => _clearApiKey(provider),
                    icon: Icon(
                      Icons.close_rounded,
                      size: 16,
                      color: hasValue ? _Palette.ink : _Palette.inkMuted,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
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
          const Icon(Icons.error_outline, size: 18, color: _Palette.ink),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                const Text(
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
                  style: const TextStyle(
                    fontSize: 12,
                    color: _Palette.inkSecondary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  'Last checked at ${formatClockTime(health.checkedAt)}',
                  style: const TextStyle(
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
      child: const Column(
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
                  style: const TextStyle(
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
                        style: const TextStyle(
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
            style: const TextStyle(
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
          const Text(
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
            style: const TextStyle(
              fontSize: 12,
              color: _Palette.inkMuted,
            ),
          ),
          const SizedBox(height: 16),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: _Palette.bg,
              border: Border.all(color: _Palette.border),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Row(
              children: <Widget>[
                const Icon(
                  Icons.upload_file_outlined,
                  size: 22,
                  color: _Palette.ink,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: file == null
                      ? const Text(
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
                              style: const TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: _Palette.ink,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              '${(file.extension ?? 'file').toUpperCase()}'
                              '${_selectedFileSize != null ? '  ·  ${formatBytes(_selectedFileSize!)}' : ''}',
                              style: const TextStyle(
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
            const LinearProgressIndicator(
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
                  const Icon(
                    Icons.close_rounded,
                    size: 16,
                    color: _Palette.ink,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        const Text(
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
                          style: const TextStyle(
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
          const Row(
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
              style: const TextStyle(
                fontSize: 12,
                fontFamily: 'monospace',
                color: _Palette.inkMuted,
              ),
            ),
          ),
          Expanded(
            child: SelectableText(
              value,
              style: const TextStyle(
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
              const Text(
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
                style: const TextStyle(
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
            const Text(
              'No files uploaded to this project yet.',
              style: TextStyle(fontSize: 12, color: _Palette.inkMuted),
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: project.uploads.length,
              separatorBuilder: (_, _) => const Divider(
                height: 16,
                thickness: 1,
                color: _Palette.border,
              ),
              itemBuilder: (_, index) {
                final item = project.uploads[index];
                return Row(
                  children: <Widget>[
                    const Icon(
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
                            style: const TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w600,
                              color: _Palette.ink,
                            ),
                          ),
                          Text(
                            item.path,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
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
                      style: const TextStyle(
                        fontSize: 12,
                        fontFamily: 'monospace',
                        color: _Palette.inkSecondary,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Text(
                      formatClockTime(item.uploadedAt),
                      style: const TextStyle(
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
