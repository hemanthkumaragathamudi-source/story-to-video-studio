import 'package:flutter/foundation.dart';

const String kFixedAnimeStyleTag = 'Anime';

const List<String> kAllowedUploadExtensions = <String>[
  'txt',
  'md',
  'docx',
  'png',
  'jpg',
  'jpeg',
  'pdf',
];

const List<String> kStoryExtensions = <String>['txt', 'md', 'docx'];

bool isStoryFilename(String filename) {
  final dot = filename.lastIndexOf('.');
  if (dot < 0 || dot == filename.length - 1) {
    return false;
  }
  final ext = filename.substring(dot + 1).toLowerCase();
  return kStoryExtensions.contains(ext);
}

@immutable
class HealthStatus {
  const HealthStatus({
    required this.isOnline,
    required this.status,
    required this.providerMode,
    required this.checkedAt,
    this.errorMessage,
  });

  final bool isOnline;
  final String status;
  final String providerMode;
  final DateTime checkedAt;
  final String? errorMessage;
}

@immutable
class UploadResult {
  const UploadResult({
    required this.projectId,
    required this.filename,
    required this.path,
    required this.sizeBytes,
    required this.uploadedAt,
  });

  final String projectId;
  final String filename;
  final String path;
  final int sizeBytes;
  final DateTime uploadedAt;

  factory UploadResult.fromJson(Map<String, dynamic> json) {
    final sizeValue = json['size_bytes'];
    return UploadResult(
      projectId: (json['project_id'] ?? '').toString(),
      filename: (json['filename'] ?? '').toString(),
      path: (json['path'] ?? '').toString(),
      sizeBytes: sizeValue is int
          ? sizeValue
          : int.tryParse(sizeValue?.toString() ?? '') ?? 0,
      uploadedAt: DateTime.now(),
    );
  }
}

const List<String> kConsistencyModes = <String>[
  'locked',
  'unlocked',
  'custom',
];

const List<String> kReferenceCategories = <String>[
  'face',
  'full_body',
  'front',
  'side',
  'back',
  'expressions',
  'outfit',
  'custom',
];

@immutable
class Character {
  const Character({
    required this.id,
    required this.projectId,
    required this.name,
    required this.description,
    this.referenceImagePath,
    this.voicePreset,
    this.voiceRate = '+0%',
    this.voicePitch = '+0Hz',
    this.voiceLanguage = 'en-US',
    this.voiceProvider = 'edge_tts',
    this.bodyType,
    this.height,
    this.hair,
    this.outfit,
    this.artStyle,
    this.accessories,
    this.personality,
    this.facialFeatures,
    this.eyeColor,
    this.characterRole,
    this.consistencyMode = 'locked',
    this.consistencyInstructions,
    this.createdAt,
    this.updatedAt,
  });

  final int id;
  final String projectId;
  final String name;
  final String description;
  final String? referenceImagePath;
  final String? voicePreset;
  final String voiceRate;
  final String voicePitch;
  final String voiceLanguage;
  final String voiceProvider;
  final String? bodyType;
  final String? height;
  final String? hair;
  final String? outfit;
  final String? artStyle;
  final String? accessories;
  final String? personality;
  final String? facialFeatures;
  final String? eyeColor;
  final String? characterRole;
  final String consistencyMode;
  final String? consistencyInstructions;
  final String? createdAt;
  final String? updatedAt;

  String? get referenceImageFilename {
    final raw = referenceImagePath?.trim();
    if (raw == null || raw.isEmpty) {
      return null;
    }
    final segments = raw.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return segments.isEmpty ? null : segments.last;
  }

  String get traitSummary {
    final parts = <String>[
      if (characterRole != null && characterRole!.isNotEmpty)
        'Role: $characterRole',
      if (bodyType != null && bodyType!.isNotEmpty) 'Build: $bodyType',
      if (height != null && height!.isNotEmpty) 'Height: $height',
      if (hair != null && hair!.isNotEmpty) 'Hair: $hair',
      if (eyeColor != null && eyeColor!.isNotEmpty) 'Eyes: $eyeColor',
      if (facialFeatures != null && facialFeatures!.isNotEmpty)
        'Face: $facialFeatures',
      if (outfit != null && outfit!.isNotEmpty) 'Outfit: $outfit',
      if (accessories != null && accessories!.isNotEmpty)
        'Accessories: $accessories',
      if (personality != null && personality!.isNotEmpty)
        'Personality: $personality',
      if (artStyle != null && artStyle!.isNotEmpty) 'Style: $artStyle',
      if (consistencyMode != 'locked') 'Consistency: $consistencyMode',
    ];
    return parts.join(' • ');
  }

  factory Character.fromJson(Map<String, dynamic> json) {
    String? cleanOpt(dynamic value) {
      final text = value?.toString().trim();
      return (text == null || text.isEmpty) ? null : text;
    }

    final rawId = json['id'];
    final id = rawId is int
        ? rawId
        : rawId is num
            ? rawId.toInt()
            : int.tryParse(rawId?.toString() ?? '') ?? 0;

    final rawMode = cleanOpt(json['consistency_mode'])?.toLowerCase();
    final mode = (rawMode != null && kConsistencyModes.contains(rawMode))
        ? rawMode
        : 'locked';

    return Character(
      id: id,
      projectId: (json['project_id'] ?? '').toString(),
      name: (json['name'] ?? '').toString(),
      description: (json['description'] ?? '').toString(),
      referenceImagePath: cleanOpt(json['reference_image_path']),
      voicePreset: cleanOpt(json['voice_preset']),
      voiceRate: cleanOpt(json['voice_rate']) ?? '+0%',
      voicePitch: cleanOpt(json['voice_pitch']) ?? '+0Hz',
      voiceLanguage: cleanOpt(json['voice_language']) ?? 'en-US',
      voiceProvider: cleanOpt(json['voice_provider']) ?? 'edge_tts',
      bodyType: cleanOpt(json['body_type']),
      height: cleanOpt(json['height']),
      hair: cleanOpt(json['hair']),
      outfit: cleanOpt(json['outfit']),
      artStyle: cleanOpt(json['art_style']),
      accessories: cleanOpt(json['accessories']),
      personality: cleanOpt(json['personality']),
      facialFeatures: cleanOpt(json['facial_features']),
      eyeColor: cleanOpt(json['eye_color']),
      characterRole: cleanOpt(json['character_role']),
      consistencyMode: mode,
      consistencyInstructions: cleanOpt(json['consistency_instructions']),
      createdAt: cleanOpt(json['created_at']),
      updatedAt: cleanOpt(json['updated_at']),
    );
  }
}

@immutable
class TtsVoice {
  const TtsVoice({
    required this.id,
    required this.label,
    required this.gender,
    required this.locale,
  });

  final String id;
  final String label;
  final String gender;
  final String locale;

  factory TtsVoice.fromJson(Map<String, dynamic> json) {
    final id = (json['id'] ?? '').toString();
    final label = (json['label'] ?? id).toString();
    return TtsVoice(
      id: id,
      label: label.isEmpty ? id : label,
      gender: (json['gender'] ?? '').toString(),
      locale: (json['locale'] ?? '').toString(),
    );
  }
}

@immutable
class Scene {
  const Scene({
    this.id,
    required this.projectId,
    required this.sceneNumber,
    required this.title,
    required this.narration,
    required this.visualPrompt,
    required this.cameraAngle,
    required this.durationSeconds,
    this.keyframePath,
    this.clipPath,
    this.audioPath,
    this.clipStale = false,
    this.audioDurationSeconds,
    this.clipDurationSeconds,
    this.updatedAt,
    this.characterIds,
    this.reviewStatus = 'draft',
    this.emotion,
    this.keyframeSource,
    this.effects = const <String, bool>{},
  });

  final int? id;
  final String projectId;
  final int sceneNumber;
  final String title;
  final String narration;
  final String visualPrompt;
  final String cameraAngle;
  final int durationSeconds;
  final String? keyframePath;
  final String? clipPath;
  final String? audioPath;
  final bool clipStale;
  final double? audioDurationSeconds;
  final double? clipDurationSeconds;
  final String? updatedAt;
  final List<int>? characterIds;
  final String reviewStatus;
  final String? emotion;
  final String? keyframeSource;
  final Map<String, bool> effects;

  String get keyframeSourceLabel {
    switch (keyframeSource) {
      case 'mock_placeholder':
        return 'MOCK';
      case 'imported':
        return 'IMPORTED';
      case 'panel':
        return 'PANEL';
      default:
        return keyframePath == null ? '' : 'LOCAL';
    }
  }

  double get effectiveDurationSeconds {
    var value = durationSeconds.toDouble();
    if (audioDurationSeconds != null && audioDurationSeconds! > value) {
      value = audioDurationSeconds!;
    }
    if (clipDurationSeconds != null && clipDurationSeconds! > value) {
      value = clipDurationSeconds!;
    }
    return value;
  }

  String? _extractBasename(String? path) {
    final raw = path?.trim();
    if (raw == null || raw.isEmpty) {
      return null;
    }
    final segments = raw.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return segments.isEmpty ? null : segments.last;
  }

  String? get keyframeFilename => _extractBasename(keyframePath);

  String? get clipFilename => _extractBasename(clipPath);

  String? get audioFilename => _extractBasename(audioPath);

  bool get isSvgKeyframe {
    final name = keyframeFilename?.toLowerCase();
    return name != null && name.endsWith('.svg');
  }

  factory Scene.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic value, {int fallback = 0}) {
      if (value is int) {
        return value;
      }
      if (value is num) {
        return value.toInt();
      }
      return int.tryParse(value?.toString() ?? '') ?? fallback;
    }

    double? parseDouble(dynamic value) {
      if (value == null) {
        return null;
      }
      if (value is num) {
        return value.toDouble();
      }
      return double.tryParse(value.toString());
    }

    final rawKeyframe = json['keyframe_path']?.toString().trim();
    final rawClip = json['clip_path']?.toString().trim();
    final rawAudio = json['audio_path']?.toString().trim();
    final rawUpdated = json['updated_at']?.toString().trim();
    final rawClipStale = json['clip_stale'];

    return Scene(
      id: json['id'] == null ? null : parseInt(json['id']),
      projectId: (json['project_id'] ?? '').toString(),
      sceneNumber: parseInt(json['scene_number'], fallback: 1),
      title: (json['title'] ?? '').toString(),
      narration: (json['narration'] ?? '').toString(),
      visualPrompt: (json['visual_prompt'] ?? '').toString(),
      cameraAngle: (json['camera_angle'] ?? 'medium shot').toString(),
      durationSeconds: parseInt(json['duration_seconds'], fallback: 3),
      keyframePath:
          (rawKeyframe == null || rawKeyframe.isEmpty) ? null : rawKeyframe,
      clipPath: (rawClip == null || rawClip.isEmpty) ? null : rawClip,
      audioPath: (rawAudio == null || rawAudio.isEmpty) ? null : rawAudio,
      clipStale: rawClipStale == true || rawClipStale == 1,
      audioDurationSeconds: parseDouble(json['audio_duration_seconds']),
      clipDurationSeconds: parseDouble(json['clip_duration_seconds']),
      updatedAt: (rawUpdated == null || rawUpdated.isEmpty) ? null : rawUpdated,
      characterIds: json['character_ids'] is List
          ? (json['character_ids'] as List)
              .map((e) => e is num ? e.toInt() : int.tryParse(e.toString()))
              .whereType<int>()
              .toList()
          : null,
      reviewStatus: (json['review_status'] ?? 'draft').toString(),
      emotion: (json['emotion']?.toString().trim().isNotEmpty ?? false)
          ? json['emotion'].toString().trim()
          : null,
      keyframeSource: (json['keyframe_source']?.toString().trim().isNotEmpty ?? false)
          ? json['keyframe_source'].toString().trim()
          : null,
      effects: parseEffectsMap(json['effects']),
    );
  }
}

@immutable
class AudioInfo {
  const AudioInfo({
    required this.status,
    required this.provider,
    required this.message,
    this.outputPath,
    this.voicePreset,
    this.durationSeconds,
    this.fallbackReason,
    this.speakersUsed = const <String>[],
    this.linesCount,
  });

  final String status;
  final String provider;
  final String message;
  final String? outputPath;
  final String? voicePreset;
  final double? durationSeconds;
  final String? fallbackReason;
  final List<String> speakersUsed;
  final int? linesCount;

  factory AudioInfo.fromJson(Map<String, dynamic> json) {
    final rawOutput = json['output_path']?.toString().trim();
    final rawVoice = json['voice_preset']?.toString().trim();
    final rawFallback = json['fallback_reason']?.toString().trim();
    final rawDuration = json['duration_seconds'];
    final duration = rawDuration is num
        ? rawDuration.toDouble()
        : double.tryParse(rawDuration?.toString() ?? '');
    final rawSpeakers = json['speakers_used'];
    final speakers = rawSpeakers is List
        ? rawSpeakers
            .map((e) => e.toString().trim())
            .where((e) => e.isNotEmpty)
            .toList()
        : const <String>[];
    final rawLines = json['lines_count'];
    final linesCount = rawLines is int
        ? rawLines
        : rawLines is num
            ? rawLines.toInt()
            : int.tryParse(rawLines?.toString() ?? '');

    return AudioInfo(
      status: (json['status'] ?? 'unknown').toString(),
      provider: (json['provider'] ?? 'mock').toString(),
      message: (json['message'] ?? '').toString(),
      outputPath: (rawOutput == null || rawOutput.isEmpty) ? null : rawOutput,
      voicePreset: (rawVoice == null || rawVoice.isEmpty) ? null : rawVoice,
      durationSeconds: duration,
      fallbackReason:
          (rawFallback == null || rawFallback.isEmpty) ? null : rawFallback,
      speakersUsed: speakers,
      linesCount: linesCount,
    );
  }
}

@immutable
class AudioResult {
  const AudioResult({
    required this.audio,
    required this.scene,
  });

  final AudioInfo audio;
  final Scene scene;

  factory AudioResult.fromJson(Map<String, dynamic> json) {
    final rawAudio = json['audio'];
    final rawScene = json['scene'];
    return AudioResult(
      audio: rawAudio is Map<String, dynamic>
          ? AudioInfo.fromJson(rawAudio)
          : const AudioInfo(
              status: 'unknown',
              provider: 'mock',
              message: 'No audio details returned by backend.',
            ),
      scene: rawScene is Map<String, dynamic>
          ? Scene.fromJson(rawScene)
          : const Scene(
              projectId: '',
              sceneNumber: 1,
              title: '',
              narration: '',
              visualPrompt: '',
              cameraAngle: 'medium shot',
              durationSeconds: 3,
            ),
    );
  }
}

@immutable
class RenderInfo {
  const RenderInfo({
    required this.status,
    required this.rendered,
    required this.message,
    this.provider,
    this.ffmpegAvailable,
    this.outputPath,
    this.details,
    this.durationSeconds,
    this.effectiveAudioDuration,
  });

  final String status;
  final bool rendered;
  final String message;
  final String? provider;
  final bool? ffmpegAvailable;
  final String? outputPath;
  final String? details;
  final double? durationSeconds;
  final double? effectiveAudioDuration;

  factory RenderInfo.fromJson(Map<String, dynamic> json) {
    double? parseDouble(dynamic value) {
      if (value == null) {
        return null;
      }
      if (value is num) {
        return value.toDouble();
      }
      return double.tryParse(value.toString());
    }

    final rawProvider = json['provider']?.toString().trim();
    final rawOutput = json['output_path']?.toString().trim();
    final rawDetails = json['details']?.toString().trim();
    final rawFfmpeg = json['ffmpeg_available'];

    return RenderInfo(
      status: (json['status'] ?? 'unknown').toString(),
      rendered: json['rendered'] == true,
      message: (json['message'] ?? '').toString(),
      provider:
          (rawProvider == null || rawProvider.isEmpty) ? null : rawProvider,
      ffmpegAvailable: rawFfmpeg is bool ? rawFfmpeg : null,
      outputPath: (rawOutput == null || rawOutput.isEmpty) ? null : rawOutput,
      details: (rawDetails == null || rawDetails.isEmpty) ? null : rawDetails,
      durationSeconds: parseDouble(json['duration_seconds']),
      effectiveAudioDuration: parseDouble(json['effective_audio_duration']),
    );
  }
}

@immutable
class RenderResult {
  const RenderResult({
    required this.render,
    required this.scene,
  });

  final RenderInfo render;
  final Scene scene;

  factory RenderResult.fromJson(Map<String, dynamic> json) {
    final rawRender = json['render'];
    final rawScene = json['scene'];
    return RenderResult(
      render: rawRender is Map<String, dynamic>
          ? RenderInfo.fromJson(rawRender)
          : const RenderInfo(
              status: 'unknown',
              rendered: false,
              message: 'No render details returned by backend.',
            ),
      scene: rawScene is Map<String, dynamic>
          ? Scene.fromJson(rawScene)
          : const Scene(
              projectId: '',
              sceneNumber: 1,
              title: '',
              narration: '',
              visualPrompt: '',
              cameraAngle: 'medium shot',
              durationSeconds: 3,
            ),
    );
  }
}

@immutable
class SplitResult {
  const SplitResult({
    required this.projectId,
    required this.filename,
    required this.sceneCount,
    required this.scenes,
    this.providerUsed,
  });

  final String projectId;
  final String filename;
  final int sceneCount;
  final List<Scene> scenes;
  final String? providerUsed;

  factory SplitResult.fromJson(Map<String, dynamic> json) {
    final rawScenes = json['scenes'];
    final scenes = rawScenes is List
        ? rawScenes
            .whereType<Map<String, dynamic>>()
            .map(Scene.fromJson)
            .toList()
        : <Scene>[];
    final countValue = json['scene_count'];
    final sceneCount = countValue is int
        ? countValue
        : int.tryParse(countValue?.toString() ?? '') ?? scenes.length;
    final rawProvider = json['provider_used']?.toString().trim();

    return SplitResult(
      projectId: (json['project_id'] ?? '').toString(),
      filename: (json['filename'] ?? '').toString(),
      sceneCount: sceneCount,
      scenes: scenes,
      providerUsed:
          (rawProvider == null || rawProvider.isEmpty) ? null : rawProvider,
    );
  }
}

@immutable
class ExportSegmentInfo {
  const ExportSegmentInfo({
    required this.sceneNumber,
    this.clipDuration,
    this.audioDuration,
    this.extendedBySeconds = 0.0,
    this.usedAudio = false,
  });

  final int sceneNumber;
  final double? clipDuration;
  final double? audioDuration;
  final double extendedBySeconds;
  final bool usedAudio;

  factory ExportSegmentInfo.fromJson(Map<String, dynamic> json) {
    double? parseDouble(dynamic value) {
      if (value == null) {
        return null;
      }
      if (value is num) {
        return value.toDouble();
      }
      return double.tryParse(value.toString());
    }

    final rawNum = json['scene_number'];
    final sceneNum = rawNum is int
        ? rawNum
        : rawNum is num
            ? rawNum.toInt()
            : int.tryParse(rawNum?.toString() ?? '') ?? 0;

    return ExportSegmentInfo(
      sceneNumber: sceneNum,
      clipDuration: parseDouble(json['clip_duration']),
      audioDuration: parseDouble(json['audio_duration']),
      extendedBySeconds: parseDouble(json['extended_by_seconds']) ?? 0.0,
      usedAudio: json['used_audio'] == true,
    );
  }
}

@immutable
class SkippedSceneInfo {
  const SkippedSceneInfo({
    required this.sceneNumber,
    required this.reason,
  });

  final int sceneNumber;
  final String reason;

  factory SkippedSceneInfo.fromJson(Map<String, dynamic> json) {
    final rawNum = json['scene_number'];
    final sceneNum = rawNum is int
        ? rawNum
        : rawNum is num
            ? rawNum.toInt()
            : int.tryParse(rawNum?.toString() ?? '') ?? 0;
    return SkippedSceneInfo(
      sceneNumber: sceneNum,
      reason: (json['reason'] ?? '').toString(),
    );
  }
}

@immutable
class ExportInfo {
  const ExportInfo({
    required this.status,
    required this.assembled,
    required this.scenesIncluded,
    required this.sizeBytes,
    required this.message,
    this.ffmpegAvailable,
    this.outputPath,
    this.details,
    this.durationSeconds,
    this.musicMixed = false,
    this.musicDuckingEnabled = false,
    this.musicWarning,
    this.segments = const <ExportSegmentInfo>[],
    this.skippedScenes = const <SkippedSceneInfo>[],
  });

  final String status;
  final bool assembled;
  final int scenesIncluded;
  final int sizeBytes;
  final String message;
  final bool? ffmpegAvailable;
  final String? outputPath;
  final String? details;
  final double? durationSeconds;
  final bool musicMixed;
  final bool musicDuckingEnabled;
  final String? musicWarning;
  final List<ExportSegmentInfo> segments;
  final List<SkippedSceneInfo> skippedScenes;

  factory ExportInfo.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic value) {
      if (value is int) {
        return value;
      }
      if (value is num) {
        return value.toInt();
      }
      return int.tryParse(value?.toString() ?? '') ?? 0;
    }

    double? parseDouble(dynamic value) {
      if (value == null) {
        return null;
      }
      if (value is num) {
        return value.toDouble();
      }
      return double.tryParse(value.toString());
    }

    final rawOutput = json['output_path']?.toString().trim();
    final rawDetails = json['details']?.toString().trim();
    final rawFfmpeg = json['ffmpeg_available'];
    final rawSegments = json['segments'];
    final rawSkipped = json['skipped_scenes'];

    return ExportInfo(
      status: (json['status'] ?? 'unknown').toString(),
      assembled: json['assembled'] == true,
      scenesIncluded: parseInt(json['scenes_included']),
      sizeBytes: parseInt(json['size_bytes']),
      message: (json['message'] ?? '').toString(),
      ffmpegAvailable: rawFfmpeg is bool ? rawFfmpeg : null,
      outputPath: (rawOutput == null || rawOutput.isEmpty) ? null : rawOutput,
      details: (rawDetails == null || rawDetails.isEmpty) ? null : rawDetails,
      durationSeconds: parseDouble(json['duration_seconds']),
      musicMixed: json['music_mixed'] == true,
      musicDuckingEnabled: json['music_ducking_enabled'] == true,
      musicWarning: (json['music_warning']?.toString().trim().isNotEmpty ?? false)
          ? json['music_warning'].toString().trim()
          : null,
      segments: rawSegments is List
          ? rawSegments
              .whereType<Map<String, dynamic>>()
              .map(ExportSegmentInfo.fromJson)
              .toList()
          : const <ExportSegmentInfo>[],
      skippedScenes: rawSkipped is List
          ? rawSkipped
              .whereType<Map<String, dynamic>>()
              .map(SkippedSceneInfo.fromJson)
              .toList()
          : const <SkippedSceneInfo>[],
    );
  }
}

@immutable
class ExportResult {
  const ExportResult({
    required this.export,
    required this.project,
    this.validation,
  });

  final ExportInfo export;
  final StudioProject project;
  final ExportValidationResult? validation;

  factory ExportResult.fromJson(Map<String, dynamic> json) {
    final rawExport = json['export'];
    final rawProject = json['project'];
    final rawVal = json['validation'] ??
        (rawExport is Map<String, dynamic> ? rawExport['validation'] : null);
    return ExportResult(
      export: rawExport is Map<String, dynamic>
          ? ExportInfo.fromJson(rawExport)
          : const ExportInfo(
              status: 'unknown',
              assembled: false,
              scenesIncluded: 0,
              sizeBytes: 0,
              message: 'No export details returned by backend.',
            ),
      project: rawProject is Map<String, dynamic>
          ? StudioProject.fromJson(rawProject)
          : StudioProject(id: '', title: '', createdAt: DateTime.now()),
      validation: rawVal is Map<String, dynamic>
          ? ExportValidationResult.fromJson(rawVal)
          : null,
    );
  }
}

class StudioProject {
  StudioProject({
    required this.id,
    required this.title,
    required this.createdAt,
    this.styleTag = kFixedAnimeStyleTag,
    List<UploadResult>? uploads,
    List<Scene>? scenes,
    List<Character>? characters,
    this.lastSplitFilename,
    this.finalVideoPath,
    this.exportStale = false,
    this.exportUpdatedAt,
    this.updatedAt,
    this.musicPath,
    this.musicVolume = 0.15,
    this.musicStartSec = 0.0,
    this.musicEndSec,
    this.musicFadeInSec = 0.5,
    this.musicFadeOutSec = 1.5,
    this.musicLoop = true,
    this.musicDuckingEnabled = true,
    this.musicDuckAmount = 0.65,
    this.productionMode = 'free_local',
    this.aspectRatio = '16:9',
    this.exportResolution = '1280x720',
    this.exportFps = 24,
    this.exportCrf = 23,
    this.exportAudioBitrate = '128k',
    this.exportOutputDir,
    this.subtitleMode = 'none',
    this.subtitleStyle = const <String, dynamic>{},
    this.lastExportValidation,
    this.offlineMode = false,
    this.budgetLimitUsd,
    this.budgetWarnUsd,
  })  : uploads = uploads ?? <UploadResult>[],
        scenes = scenes ?? <Scene>[],
        characters = characters ?? <Character>[];

  final String id;
  final String title;
  final String styleTag;
  final DateTime createdAt;
  final List<UploadResult> uploads;
  final List<Scene> scenes;
  final List<Character> characters;
  String? lastSplitFilename;
  String? finalVideoPath;
  bool exportStale;
  DateTime? exportUpdatedAt;
  DateTime? updatedAt;
  String? musicPath;
  double musicVolume;
  double musicStartSec;
  double? musicEndSec;
  double musicFadeInSec;
  double musicFadeOutSec;
  bool musicLoop;
  bool musicDuckingEnabled;
  double musicDuckAmount;
  String productionMode;
  String aspectRatio;
  String exportResolution;
  int exportFps;
  int exportCrf;
  String exportAudioBitrate;
  String? exportOutputDir;
  String subtitleMode;
  Map<String, dynamic> subtitleStyle;
  ExportValidationResult? lastExportValidation;
  bool offlineMode;
  double? budgetLimitUsd;
  double? budgetWarnUsd;

  String? get musicFilename {
    final raw = musicPath?.trim();
    if (raw == null || raw.isEmpty) {
      return null;
    }
    final segments = raw.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return segments.isEmpty ? null : segments.last;
  }

  double get totalEffectiveDurationSeconds {
    return scenes.fold<double>(
      0.0,
      (sum, scene) => sum + scene.effectiveDurationSeconds,
    );
  }

  String? get finalVideoFilename {
    final raw = finalVideoPath?.trim();
    if (raw == null || raw.isEmpty) {
      return null;
    }
    final segments = raw.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return segments.isEmpty ? null : segments.last;
  }

  String? get latestStoryFilename {
    for (final upload in uploads) {
      if (isStoryFilename(upload.filename)) {
        return upload.filename;
      }
    }
    return lastSplitFilename;
  }

  factory StudioProject.fromJson(Map<String, dynamic> json) {
    final rawStyle = (json['style'] ?? kFixedAnimeStyleTag).toString().trim();
    final rawCreatedAt = json['created_at']?.toString();
    final parsedCreatedAt = rawCreatedAt != null
        ? DateTime.tryParse(rawCreatedAt)?.toLocal()
        : null;
    final rawExportUpdatedAt = json['export_updated_at']?.toString();
    final rawUpdatedAt = json['updated_at']?.toString();
    final rawFinalVideo = json['final_video_path']?.toString().trim();
    final rawExportStale = json['export_stale'];

    return StudioProject(
      id: (json['project_id'] ?? '').toString(),
      title: (json['title'] ?? '').toString(),
      styleTag: rawStyle.isEmpty ? kFixedAnimeStyleTag : rawStyle,
      createdAt: parsedCreatedAt ?? DateTime.now(),
      finalVideoPath: (rawFinalVideo == null || rawFinalVideo.isEmpty)
          ? null
          : rawFinalVideo,
      exportStale: rawExportStale == true || rawExportStale == 1,
      exportUpdatedAt: rawExportUpdatedAt != null
          ? DateTime.tryParse(rawExportUpdatedAt)?.toLocal()
          : null,
      updatedAt:
          rawUpdatedAt != null ? DateTime.tryParse(rawUpdatedAt)?.toLocal() : null,
      musicPath: (json['music_path']?.toString().trim().isNotEmpty ?? false)
          ? json['music_path'].toString().trim()
          : null,
      musicVolume: json['music_volume'] is num
          ? (json['music_volume'] as num).toDouble()
          : double.tryParse(json['music_volume']?.toString() ?? '') ?? 0.15,
      musicStartSec: json['music_start_sec'] is num
          ? (json['music_start_sec'] as num).toDouble()
          : double.tryParse(json['music_start_sec']?.toString() ?? '') ?? 0.0,
      musicEndSec: json['music_end_sec'] is num
          ? (json['music_end_sec'] as num).toDouble()
          : double.tryParse(json['music_end_sec']?.toString() ?? ''),
      musicFadeInSec: json['music_fade_in_sec'] is num
          ? (json['music_fade_in_sec'] as num).toDouble()
          : double.tryParse(json['music_fade_in_sec']?.toString() ?? '') ?? 0.5,
      musicFadeOutSec: json['music_fade_out_sec'] is num
          ? (json['music_fade_out_sec'] as num).toDouble()
          : double.tryParse(json['music_fade_out_sec']?.toString() ?? '') ?? 1.5,
      musicLoop: json['music_loop'] == null
          ? true
          : (json['music_loop'] == true || json['music_loop'] == 1),
      musicDuckingEnabled: json['music_ducking_enabled'] == null
          ? true
          : (json['music_ducking_enabled'] == true ||
              json['music_ducking_enabled'] == 1),
      musicDuckAmount: json['music_duck_amount'] is num
          ? (json['music_duck_amount'] as num).toDouble()
          : double.tryParse(json['music_duck_amount']?.toString() ?? '') ?? 0.65,
      productionMode: (json['production_mode']?.toString().trim().isNotEmpty ?? false)
          ? json['production_mode'].toString().trim()
          : 'free_local',
      aspectRatio: (json['aspect_ratio']?.toString().trim().isNotEmpty ?? false)
          ? json['aspect_ratio'].toString().trim()
          : '16:9',
      exportResolution:
          (json['export_resolution']?.toString().trim().isNotEmpty ?? false)
              ? json['export_resolution'].toString().trim()
              : '1280x720',
      exportFps: json['export_fps'] is num
          ? (json['export_fps'] as num).toInt()
          : int.tryParse(json['export_fps']?.toString() ?? '') ?? 24,
      exportCrf: json['export_crf'] is num
          ? (json['export_crf'] as num).toInt()
          : int.tryParse(json['export_crf']?.toString() ?? '') ?? 23,
      exportAudioBitrate:
          (json['export_audio_bitrate']?.toString().trim().isNotEmpty ?? false)
              ? json['export_audio_bitrate'].toString().trim()
              : '128k',
      exportOutputDir:
          (json['export_output_dir']?.toString().trim().isNotEmpty ?? false)
              ? json['export_output_dir'].toString().trim()
              : null,
      subtitleMode:
          (json['subtitle_mode']?.toString().trim().isNotEmpty ?? false)
              ? json['subtitle_mode'].toString().trim()
              : 'none',
      subtitleStyle: json['subtitle_style'] is Map<String, dynamic>
          ? json['subtitle_style'] as Map<String, dynamic>
          : const <String, dynamic>{},
      lastExportValidation:
          json['last_export_validation'] is Map<String, dynamic>
              ? ExportValidationResult.fromJson(
                  json['last_export_validation'] as Map<String, dynamic>,
                )
              : null,
      offlineMode: json['offline_mode'] == true || json['offline_mode'] == 1,
      budgetLimitUsd: json['budget_limit_usd'] is num
          ? (json['budget_limit_usd'] as num).toDouble()
          : double.tryParse(json['budget_limit_usd']?.toString() ?? ''),
      budgetWarnUsd: json['budget_warn_usd'] is num
          ? (json['budget_warn_usd'] as num).toDouble()
          : double.tryParse(json['budget_warn_usd']?.toString() ?? ''),
    );
  }
}

@immutable
class PanelDialogueLine {
  const PanelDialogueLine({
    required this.speaker,
    required this.line,
  });

  final String speaker;
  final String line;

  factory PanelDialogueLine.fromJson(Map<String, dynamic> json) {
    return PanelDialogueLine(
      speaker: (json['speaker'] ?? 'Speaker').toString(),
      line: (json['line'] ?? '').toString(),
    );
  }
}

@immutable
class PanelAnalysis {
  const PanelAnalysis({
    required this.title,
    required this.narration,
    required this.dialogue,
    required this.visualPrompt,
    required this.cameraAngle,
    required this.durationSeconds,
    required this.detectedCharacters,
  });

  final String title;
  final String narration;
  final List<PanelDialogueLine> dialogue;
  final String visualPrompt;
  final String cameraAngle;
  final int durationSeconds;
  final List<String> detectedCharacters;

  factory PanelAnalysis.fromJson(Map<String, dynamic> json) {
    final rawDialogue = json['dialogue'];
    final dialogue = rawDialogue is List
        ? rawDialogue
            .whereType<Map<String, dynamic>>()
            .map(PanelDialogueLine.fromJson)
            .toList()
        : <PanelDialogueLine>[];

    final rawChars = json['detected_characters'];
    final chars = rawChars is List
        ? rawChars
            .map((item) => item.toString().trim())
            .where((item) => item.isNotEmpty)
            .toList()
        : <String>[];

    final rawDuration = json['duration_seconds'];
    final duration = rawDuration is int
        ? rawDuration
        : rawDuration is num
            ? rawDuration.toInt()
            : int.tryParse(rawDuration?.toString() ?? '') ?? 5;

    return PanelAnalysis(
      title: (json['title'] ?? '').toString(),
      narration: (json['narration'] ?? '').toString(),
      dialogue: dialogue,
      visualPrompt: (json['visual_prompt'] ?? '').toString(),
      cameraAngle: (json['camera_angle'] ?? 'medium shot').toString(),
      durationSeconds: duration,
      detectedCharacters: chars,
    );
  }
}

@immutable
class PanelAnalyzeResult {
  const PanelAnalyzeResult({
    required this.analysis,
    required this.scene,
    required this.providerUsed,
  });

  final PanelAnalysis analysis;
  final Scene scene;
  final String providerUsed;

  factory PanelAnalyzeResult.fromJson(Map<String, dynamic> json) {
    final rawAnalysis = json['analysis'];
    final rawScene = json['scene'];
    return PanelAnalyzeResult(
      analysis: rawAnalysis is Map<String, dynamic>
          ? PanelAnalysis.fromJson(rawAnalysis)
          : const PanelAnalysis(
              title: '',
              narration: '',
              dialogue: <PanelDialogueLine>[],
              visualPrompt: '',
              cameraAngle: 'medium shot',
              durationSeconds: 5,
              detectedCharacters: <String>[],
            ),
      scene: rawScene is Map<String, dynamic>
          ? Scene.fromJson(rawScene)
          : const Scene(
              projectId: '',
              sceneNumber: 1,
              title: '',
              narration: '',
              visualPrompt: '',
              cameraAngle: 'medium shot',
              durationSeconds: 5,
            ),
      providerUsed: (json['provider_used'] ?? 'gemini_vision').toString(),
    );
  }
}

/// Converts a human-readable title into a URL-safe project_id that matches
/// the backend pattern `^[A-Za-z0-9_-]+$`.
String slugifyProjectId(String title) {
  final normalized = title
      .trim()
      .toLowerCase()
      .replaceAll(RegExp(r'[^a-z0-9]+'), '-')
      .replaceAll(RegExp(r'^-+|-+$'), '');
  if (normalized.isEmpty) {
    return 'untitled-project';
  }
  return normalized.length > 48
      ? normalized.substring(0, 48).replaceAll(RegExp(r'-+$'), '')
      : normalized;
}

String buildUniqueProjectId(String title, Iterable<String> existingIds) {
  final base = slugifyProjectId(title);
  final used = existingIds.toSet();
  if (!used.contains(base)) {
    return base;
  }
  var suffix = 2;
  while (used.contains('$base-$suffix')) {
    suffix++;
  }
  return '$base-$suffix';
}

String formatBytes(int bytes) {
  if (bytes < 1024) {
    return '$bytes B';
  }
  if (bytes < 1024 * 1024) {
    return '${(bytes / 1024).toStringAsFixed(1)} KB';
  }
  return '${(bytes / (1024 * 1024)).toStringAsFixed(2)} MB';
}

String formatClockTime(DateTime time) {
  final h = time.hour.toString().padLeft(2, '0');
  final m = time.minute.toString().padLeft(2, '0');
  final s = time.second.toString().padLeft(2, '0');
  return '$h:$m:$s';
}

// ===========================================================================
// Milestone B Models — Shots, Jobs, Readiness & Persisted Uploads
// ===========================================================================

const List<String> kCameraMovements = <String>[
  'static',
  'zoom_in',
  'zoom_out',
  'pan_left',
  'pan_right',
  'pan_up',
  'pan_down',
  'focus_zoom_top',
  'focus_zoom_bottom',
  'focus_zoom_left',
  'focus_zoom_right',
  'subtle_tilt',
  'dramatic_shake',
  'impact_zoom',
];

const List<String> kShotTransitions = <String>[
  'cut',
  'fade',
  'crossfade',
  'flash_white',
];

const List<String> kVfxKeys = <String>[
  'vignette',
  'dramatic_lighting',
  'glow',
  'impact_flash',
  'screen_shake',
  'speed_lines',
  'rain',
  'fog',
  'dust_particles',
  'film_grain',
];

const List<String> kProductionModes = <String>[
  'free_local',
  'free_experimental',
  'premium',
];

const List<String> kAspectRatios = <String>[
  '16:9',
  '9:16',
  '1:1',
];

String formatProductionModeLabel(String mode) {
  switch (mode) {
    case 'free_local':
      return 'Free Local';
    case 'free_experimental':
      return 'Free Experimental';
    case 'premium':
      return 'Premium (Paid)';
    default:
      return mode;
  }
}

Map<String, bool> parseEffectsMap(dynamic raw) {
  if (raw is! Map) {
    return const <String, bool>{};
  }
  final out = <String, bool>{};
  raw.forEach((key, value) {
    final k = key.toString().trim();
    if (k.isNotEmpty && value == true) {
      out[k] = true;
    }
  });
  return out;
}

@immutable
class Shot {
  const Shot({
    required this.id,
    required this.projectId,
    required this.sceneId,
    required this.shotNumber,
    required this.description,
    this.cameraAngle = 'medium shot',
    this.cameraMovement = 'zoom_in',
    this.durationSeconds = 3.0,
    this.keyframePath,
    this.clipPath,
    this.clipStale = false,
    this.dialogueText,
    this.sfxPath,
    this.transition = 'cut',
    this.updatedAt,
    this.reviewStatus = 'draft',
    this.keyframeSource,
    this.effects = const <String, bool>{},
  });

  final int id;
  final String projectId;
  final int sceneId;
  final int shotNumber;
  final String description;
  final String cameraAngle;
  final String cameraMovement;
  final double durationSeconds;
  final String? keyframePath;
  final String? clipPath;
  final bool clipStale;
  final String? dialogueText;
  final String? sfxPath;
  final String transition;
  final String? updatedAt;
  final String reviewStatus;
  final String? keyframeSource;
  final Map<String, bool> effects;

  String get keyframeSourceLabel {
    switch (keyframeSource) {
      case 'mock_placeholder':
        return 'MOCK';
      case 'imported':
        return 'IMPORTED';
      case 'panel':
        return 'PANEL';
      default:
        return keyframePath == null ? '' : 'LOCAL';
    }
  }

  String? _basename(String? raw) {
    final t = raw?.trim();
    if (t == null || t.isEmpty) {
      return null;
    }
    final parts = t.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return parts.isEmpty ? null : parts.last;
  }

  String? get keyframeFilename => _basename(keyframePath);
  String? get clipFilename => _basename(clipPath);
  String? get sfxFilename => _basename(sfxPath);

  factory Shot.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic v, {int fallback = 0}) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? fallback;
    double parseDouble(dynamic v, {double fallback = 3.0}) => v is num
        ? v.toDouble()
        : double.tryParse(v?.toString() ?? '') ?? fallback;
    String? optStr(dynamic v) {
      final t = v?.toString().trim();
      return (t == null || t.isEmpty) ? null : t;
    }

    return Shot(
      id: parseInt(json['id']),
      projectId: (json['project_id'] ?? '').toString(),
      sceneId: parseInt(json['scene_id']),
      shotNumber: parseInt(json['shot_number'], fallback: 1),
      description: (json['description'] ?? '').toString(),
      cameraAngle: (json['camera_angle'] ?? 'medium shot').toString(),
      cameraMovement: (json['camera_movement'] ?? 'zoom_in').toString(),
      durationSeconds: parseDouble(json['duration_seconds'], fallback: 3.0),
      keyframePath: optStr(json['keyframe_path']),
      clipPath: optStr(json['clip_path']),
      clipStale: json['clip_stale'] == true || json['clip_stale'] == 1,
      dialogueText: optStr(json['dialogue_text']),
      sfxPath: optStr(json['sfx_path']),
      transition: (json['transition'] ?? 'cut').toString(),
      updatedAt: optStr(json['updated_at']),
      reviewStatus: (json['review_status'] ?? 'draft').toString(),
      keyframeSource: optStr(json['keyframe_source']),
      effects: parseEffectsMap(json['effects']),
    );
  }
}

@immutable
class StudioJob {
  const StudioJob({
    required this.jobId,
    required this.projectId,
    required this.jobType,
    required this.status,
    this.targetKey = '',
    this.progressCurrent = 0,
    this.progressTotal = 1,
    this.progressPercent = 0,
    this.currentStep = '',
    this.errorMessage,
    this.retryCount = 0,
    this.cancelRequested = false,
    this.createdAt,
    this.startedAt,
    this.finishedAt,
  });

  final String jobId;
  final String projectId;
  final String jobType;
  final String status;
  final String targetKey;
  final int progressCurrent;
  final int progressTotal;
  final int progressPercent;
  final String currentStep;
  final String? errorMessage;
  final int retryCount;
  final bool cancelRequested;
  final DateTime? createdAt;
  final DateTime? startedAt;
  final DateTime? finishedAt;

  bool get isActive => status == 'queued' || status == 'running';
  bool get canRetry =>
      status == 'failed' || status == 'cancelled' || status == 'interrupted';

  factory StudioJob.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic v, {int fallback = 0}) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? fallback;
    DateTime? parseDt(dynamic v) {
      final t = v?.toString();
      return t == null ? null : DateTime.tryParse(t)?.toLocal();
    }
    final err = json['error_message']?.toString().trim();

    return StudioJob(
      jobId: (json['job_id'] ?? '').toString(),
      projectId: (json['project_id'] ?? '').toString(),
      jobType: (json['job_type'] ?? '').toString(),
      status: (json['status'] ?? 'unknown').toString(),
      targetKey: (json['target_key'] ?? '').toString(),
      progressCurrent: parseInt(json['progress_current']),
      progressTotal: parseInt(json['progress_total'], fallback: 1),
      progressPercent: parseInt(json['progress_percent']),
      currentStep: (json['current_step'] ?? '').toString(),
      errorMessage: (err == null || err.isEmpty) ? null : err,
      retryCount: parseInt(json['retry_count']),
      cancelRequested:
          json['cancel_requested'] == true || json['cancel_requested'] == 1,
      createdAt: parseDt(json['created_at']),
      startedAt: parseDt(json['started_at']),
      finishedAt: parseDt(json['finished_at']),
    );
  }
}

@immutable
class SceneReadiness {
  const SceneReadiness({
    required this.sceneNumber,
    required this.title,
    this.hasKeyframe = false,
    this.isSvgKeyframe = false,
    this.hasAudio = false,
    this.hasClip = false,
    this.clipStale = false,
    this.audioLongerThanClip = false,
    this.shotCount = 0,
    this.missingDiskFiles = const <String>[],
  });

  final int sceneNumber;
  final String title;
  final bool hasKeyframe;
  final bool isSvgKeyframe;
  final bool hasAudio;
  final bool hasClip;
  final bool clipStale;
  final bool audioLongerThanClip;
  final int shotCount;
  final List<String> missingDiskFiles;

  factory SceneReadiness.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic v, {int fallback = 0}) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? fallback;
    final rawMissing = json['missing_disk_files'];
    return SceneReadiness(
      sceneNumber: parseInt(json['scene_number'], fallback: 1),
      title: (json['title'] ?? '').toString(),
      hasKeyframe: json['has_keyframe'] == true,
      isSvgKeyframe: json['is_svg_keyframe'] == true,
      hasAudio: json['has_audio'] == true,
      hasClip: json['has_clip'] == true,
      clipStale: json['clip_stale'] == true,
      audioLongerThanClip: json['audio_longer_than_clip'] == true,
      shotCount: parseInt(json['shot_count']),
      missingDiskFiles: rawMissing is List
          ? rawMissing.map((e) => e.toString()).toList()
          : const <String>[],
    );
  }
}

@immutable
class ProjectReadiness {
  const ProjectReadiness({
    required this.projectId,
    this.totalScenes = 0,
    this.readyClips = 0,
    this.staleClips = 0,
    this.missingAssetsCount = 0,
    this.failedJobsCount = 0,
    this.activeJobsCount = 0,
    this.exportStale = false,
    this.hasFinalVideo = false,
    this.canExport = false,
    this.blockers = const <String>[],
    this.warnings = const <String>[],
    this.scenes = const <SceneReadiness>[],
  });

  final String projectId;
  final int totalScenes;
  final int readyClips;
  final int staleClips;
  final int missingAssetsCount;
  final int failedJobsCount;
  final int activeJobsCount;
  final bool exportStale;
  final bool hasFinalVideo;
  final bool canExport;
  final List<String> blockers;
  final List<String> warnings;
  final List<SceneReadiness> scenes;

  factory ProjectReadiness.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic v) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? 0;
    List<String> strList(dynamic raw) => raw is List
        ? raw.map((e) => e.toString()).where((e) => e.isNotEmpty).toList()
        : const <String>[];
    final rawScenes = json['scenes'];
    return ProjectReadiness(
      projectId: (json['project_id'] ?? '').toString(),
      totalScenes: parseInt(json['total_scenes']),
      readyClips: parseInt(json['ready_clips']),
      staleClips: parseInt(json['stale_clips']),
      missingAssetsCount: parseInt(json['missing_assets_count']),
      failedJobsCount: parseInt(json['failed_jobs_count']),
      activeJobsCount: parseInt(json['active_jobs_count']),
      exportStale: json['export_stale'] == true,
      hasFinalVideo: json['has_final_video'] == true,
      canExport: json['can_export'] == true,
      blockers: strList(json['blockers']),
      warnings: strList(json['warnings']),
      scenes: rawScenes is List
          ? rawScenes
              .whereType<Map<String, dynamic>>()
              .map(SceneReadiness.fromJson)
              .toList()
          : const <SceneReadiness>[],
    );
  }
}

// ===========================================================================
// Milestone C Models — Document Pages, OCR, Story Analysis, Multi-Ref Images
// ===========================================================================

@immutable
class OcrCapabilities {
  const OcrCapabilities({
    this.localOcrAvailable = false,
    this.engine,
    this.pdfTextAvailable = false,
    this.pdfRenderAvailable = false,
  });

  final bool localOcrAvailable;
  final String? engine;
  final bool pdfTextAvailable;
  final bool pdfRenderAvailable;

  factory OcrCapabilities.fromJson(Map<String, dynamic> json) {
    final eng = json['engine']?.toString().trim();
    return OcrCapabilities(
      localOcrAvailable: json['local_ocr_available'] == true,
      engine: (eng == null || eng.isEmpty) ? null : eng,
      pdfTextAvailable: json['pdf_text_available'] == true,
      pdfRenderAvailable: json['pdf_render_available'] == true,
    );
  }
}

@immutable
class DocumentPage {
  const DocumentPage({
    required this.id,
    required this.projectId,
    required this.sourceFilename,
    required this.pageNumber,
    this.pageType = 'image',
    this.imagePath,
    this.extractedText = '',
    this.ocrProvider,
    this.readingOrder = 'ltr',
    this.ocrRegions = const <Map<String, dynamic>>[],
  });

  final int id;
  final String projectId;
  final String sourceFilename;
  final int pageNumber;
  final String pageType;
  final String? imagePath;
  final String extractedText;
  final String? ocrProvider;
  final String readingOrder;
  final List<Map<String, dynamic>> ocrRegions;

  factory DocumentPage.fromJson(Map<String, dynamic> json) {
    int parseInt(dynamic v, {int fallback = 0}) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? fallback;
    final rawImg = json['image_path']?.toString().trim();
    final rawProv = json['ocr_provider']?.toString().trim();
    final rawRegions = json['ocr_regions'];

    return DocumentPage(
      id: parseInt(json['id']),
      projectId: (json['project_id'] ?? '').toString(),
      sourceFilename: (json['source_filename'] ?? '').toString(),
      pageNumber: parseInt(json['page_number'], fallback: 1),
      pageType: (json['page_type'] ?? 'image').toString(),
      imagePath: (rawImg == null || rawImg.isEmpty) ? null : rawImg,
      extractedText: (json['extracted_text'] ?? '').toString(),
      ocrProvider: (rawProv == null || rawProv.isEmpty) ? null : rawProv,
      readingOrder: (json['reading_order'] ?? 'ltr').toString(),
      ocrRegions: rawRegions is List
          ? rawRegions.whereType<Map<String, dynamic>>().toList()
          : const <Map<String, dynamic>>[],
    );
  }
}

@immutable
class StoryAnalysisRecord {
  const StoryAnalysisRecord({
    required this.id,
    required this.projectId,
    required this.providerUsed,
    this.sourceFilename,
    this.plotSummary = '',
    this.subplots = const <String>[],
    this.characters = const <Map<String, dynamic>>[],
    this.relationships = const <String>[],
    this.locations = const <String>[],
    this.events = const <String>[],
    this.actions = const <String>[],
    this.emotionalMoments = const <Map<String, dynamic>>[],
  });

  final int id;
  final String projectId;
  final String providerUsed;
  final String? sourceFilename;
  final String plotSummary;
  final List<String> subplots;
  final List<Map<String, dynamic>> characters;
  final List<String> relationships;
  final List<String> locations;
  final List<String> events;
  final List<String> actions;
  final List<Map<String, dynamic>> emotionalMoments;

  factory StoryAnalysisRecord.fromJson(Map<String, dynamic> json) {
    final analysis = json['analysis'] is Map<String, dynamic>
        ? json['analysis'] as Map<String, dynamic>
        : const <String, dynamic>{};
    List<String> strList(dynamic raw) => raw is List
        ? raw.map((e) => e.toString()).where((e) => e.trim().isNotEmpty).toList()
        : const <String>[];
    List<Map<String, dynamic>> mapList(dynamic raw) => raw is List
        ? raw.whereType<Map<String, dynamic>>().toList()
        : const <Map<String, dynamic>>[];

    return StoryAnalysisRecord(
      id: json['id'] is num ? (json['id'] as num).toInt() : 0,
      projectId: (json['project_id'] ?? '').toString(),
      providerUsed: (json['provider_used'] ?? 'rule_based').toString(),
      sourceFilename: json['source_filename']?.toString(),
      plotSummary: (analysis['plot_summary'] ?? '').toString(),
      subplots: strList(analysis['subplots']),
      characters: mapList(analysis['characters']),
      relationships: strList(analysis['relationships']),
      locations: strList(analysis['locations']),
      events: strList(analysis['events']),
      actions: strList(analysis['actions']),
      emotionalMoments: mapList(analysis['emotional_moments']),
    );
  }
}

@immutable
class CharacterOutfit {
  const CharacterOutfit({
    required this.id,
    required this.projectId,
    required this.characterId,
    required this.name,
    this.description,
    this.isDefault = false,
    this.sortOrder = 0,
    this.createdAt,
    this.updatedAt,
  });

  final int id;
  final String projectId;
  final int characterId;
  final String name;
  final String? description;
  final bool isDefault;
  final int sortOrder;
  final String? createdAt;
  final String? updatedAt;

  factory CharacterOutfit.fromJson(Map<String, dynamic> json) {
    String? cleanOpt(dynamic v) {
      final t = v?.toString().trim();
      return (t == null || t.isEmpty) ? null : t;
    }

    int? optInt(dynamic v) {
      if (v is int) return v;
      if (v is num) return v.toInt();
      return int.tryParse(v?.toString() ?? '');
    }

    return CharacterOutfit(
      id: optInt(json['id']) ?? 0,
      projectId: (json['project_id'] ?? '').toString(),
      characterId: optInt(json['character_id']) ?? 0,
      name: (json['name'] ?? '').toString(),
      description: cleanOpt(json['description']),
      isDefault: json['is_default'] == true || json['is_default'] == 1,
      sortOrder: optInt(json['sort_order']) ?? 0,
      createdAt: cleanOpt(json['created_at']),
      updatedAt: cleanOpt(json['updated_at']),
    );
  }
}

@immutable
class CharacterReferenceItem {
  const CharacterReferenceItem({
    required this.id,
    required this.projectId,
    required this.characterId,
    required this.imagePath,
    this.label,
    this.category = 'custom',
    this.description,
    this.isPrimary = false,
    this.sortOrder = 0,
    this.mimeType,
    this.width,
    this.height,
    this.sizeBytes,
    this.outfitId,
    this.createdAt,
  });

  final int id;
  final String projectId;
  final int characterId;
  final String imagePath;
  final String? label;
  final String category;
  final String? description;
  final bool isPrimary;
  final int sortOrder;
  final String? mimeType;
  final int? width;
  final int? height;
  final int? sizeBytes;
  final int? outfitId;
  final String? createdAt;

  String get filename {
    final segments = imagePath.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return segments.isEmpty ? imagePath : segments.last;
  }

  factory CharacterReferenceItem.fromJson(Map<String, dynamic> json) {
    String? cleanOpt(dynamic v) {
      final t = v?.toString().trim();
      return (t == null || t.isEmpty) ? null : t;
    }

    int? optInt(dynamic v) {
      if (v is int) return v;
      if (v is num) return v.toInt();
      return int.tryParse(v?.toString() ?? '');
    }

    final rawCat = cleanOpt(json['category'])?.toLowerCase();
    final cat = (rawCat != null && kReferenceCategories.contains(rawCat))
        ? rawCat
        : 'custom';

    return CharacterReferenceItem(
      id: optInt(json['id']) ?? 0,
      projectId: (json['project_id'] ?? '').toString(),
      characterId: optInt(json['character_id']) ?? 0,
      imagePath: (json['image_path'] ?? '').toString(),
      label: cleanOpt(json['label']),
      category: cat,
      description: cleanOpt(json['description']),
      isPrimary: json['is_primary'] == true || json['is_primary'] == 1,
      sortOrder: optInt(json['sort_order']) ?? 0,
      mimeType: cleanOpt(json['mime_type']),
      width: optInt(json['width']),
      height: optInt(json['height']),
      sizeBytes: optInt(json['size_bytes']),
      outfitId: optInt(json['outfit_id']),
      createdAt: cleanOpt(json['created_at']),
    );
  }
}

// ===========================================================================
// Milestone D Models — Image Assets, Video Providers, Cost Estimates & Usage
// ===========================================================================

@immutable
class ImageAsset {
  const ImageAsset({
    required this.id,
    required this.projectId,
    required this.filePath,
    required this.originalFilename,
    required this.sourceType,
    this.mimeType = 'image/png',
    this.width,
    this.height,
    this.sizeBytes = 0,
    this.label,
    this.characterId,
    this.createdAt,
  });

  final int id;
  final String projectId;
  final String filePath;
  final String originalFilename;
  final String sourceType;
  final String mimeType;
  final int? width;
  final int? height;
  final int sizeBytes;
  final String? label;
  final int? characterId;
  final DateTime? createdAt;

  String get filename {
    final parts = filePath.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return parts.isEmpty ? originalFilename : parts.last;
  }

  String get sourceBadge {
    switch (sourceType) {
      case 'mock_placeholder':
        return 'MOCK';
      case 'panel':
        return 'PANEL';
      case 'imported':
      default:
        return 'IMPORTED';
    }
  }

  String get dimensionsLabel {
    if (width != null && height != null) {
      return '${width}x$height';
    }
    return '';
  }

  factory ImageAsset.fromJson(Map<String, dynamic> json) {
    int? optInt(dynamic v) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '');
    final rawLabel = json['label']?.toString().trim();
    final rawCreated = json['created_at']?.toString();
    return ImageAsset(
      id: optInt(json['id']) ?? 0,
      projectId: (json['project_id'] ?? '').toString(),
      filePath: (json['file_path'] ?? '').toString(),
      originalFilename: (json['original_filename'] ?? '').toString(),
      sourceType: (json['source_type'] ?? 'imported').toString(),
      mimeType: (json['mime_type'] ?? 'image/png').toString(),
      width: optInt(json['width']),
      height: optInt(json['height']),
      sizeBytes: optInt(json['size_bytes']) ?? 0,
      label: (rawLabel == null || rawLabel.isEmpty) ? null : rawLabel,
      characterId: optInt(json['character_id']),
      createdAt: rawCreated != null
          ? DateTime.tryParse(rawCreated)?.toLocal()
          : null,
    );
  }
}

@immutable
class VideoProviderInfo {
  const VideoProviderInfo({
    required this.providerId,
    required this.label,
    this.isPaid = false,
    this.isMock = false,
    this.supportedDurations = const <int>[],
    this.supportedAspectRatios = const <String>[],
  });

  final String providerId;
  final String label;
  final bool isPaid;
  final bool isMock;
  final List<int> supportedDurations;
  final List<String> supportedAspectRatios;

  factory VideoProviderInfo.fromJson(Map<String, dynamic> json) {
    final rawDurs = json['supported_durations'];
    final rawRatios = json['supported_aspect_ratios'];
    return VideoProviderInfo(
      providerId: (json['provider_id'] ?? '').toString(),
      label: (json['label'] ?? json['provider_id'] ?? '').toString(),
      isPaid: json['is_paid'] == true,
      isMock: json['is_mock'] == true,
      supportedDurations: rawDurs is List
          ? rawDurs
              .map((e) => e is num ? e.toInt() : int.tryParse(e.toString()))
              .whereType<int>()
              .toList()
          : const <int>[],
      supportedAspectRatios: rawRatios is List
          ? rawRatios.map((e) => e.toString()).toList()
          : const <String>[],
    );
  }
}

@immutable
class RenderEstimate {
  const RenderEstimate({
    required this.provider,
    required this.isPaid,
    required this.approvalRequired,
    required this.estimatedUsd,
    this.productionMode = 'free_local',
    this.scenesCount = 0,
    this.totalDurationSeconds = 0.0,
    this.notes = '',
  });

  final String provider;
  final bool isPaid;
  final bool approvalRequired;
  final double estimatedUsd;
  final String productionMode;
  final int scenesCount;
  final double totalDurationSeconds;
  final String notes;

  factory RenderEstimate.fromJson(Map<String, dynamic> json) {
    double toDouble(dynamic v) => v is num
        ? v.toDouble()
        : double.tryParse(v?.toString() ?? '') ?? 0.0;
    int toInt(dynamic v) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? 0;
    return RenderEstimate(
      provider: (json['provider'] ?? 'ffmpeg').toString(),
      isPaid: json['is_paid'] == true,
      approvalRequired: json['approval_required'] == true,
      estimatedUsd: toDouble(json['estimated_usd']),
      productionMode: (json['production_mode'] ?? 'free_local').toString(),
      scenesCount: toInt(json['scenes_count']),
      totalDurationSeconds: toDouble(
        json['total_duration_seconds'] ?? json['duration_seconds'],
      ),
      notes: (json['notes'] ?? '').toString(),
    );
  }
}

@immutable
class UsageSummary {
  const UsageSummary({
    required this.projectId,
    this.totalRequests = 0,
    this.totalEstimatedCostUsd = 0.0,
    this.byProvider = const <Map<String, dynamic>>[],
  });

  final String projectId;
  final int totalRequests;
  final double totalEstimatedCostUsd;
  final List<Map<String, dynamic>> byProvider;

  factory UsageSummary.fromJson(Map<String, dynamic> json) {
    int toInt(dynamic v) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? 0;
    double toDouble(dynamic v) => v is num
        ? v.toDouble()
        : double.tryParse(v?.toString() ?? '') ?? 0.0;
    final rawBy = json['by_provider'] ?? json['entries'];
    return UsageSummary(
      projectId: (json['project_id'] ?? '').toString(),
      totalRequests: toInt(json['total_requests'] ?? json['count']),
      totalEstimatedCostUsd: toDouble(
        json['total_estimated_cost_usd'] ?? json['total_estimated_usd'],
      ),
      byProvider: rawBy is List
          ? rawBy.whereType<Map<String, dynamic>>().toList()
          : const <Map<String, dynamic>>[],
    );
  }
}

// ===========================================================================
// Milestone E Models — Voice Providers, SFX Timeline & Audio Licensing
// ===========================================================================

const List<String> kSfxCategories = <String>[
  'impact',
  'footsteps',
  'rain',
  'wind',
  'door',
  'movement',
  'environment',
  'custom',
];

const List<String> kVoiceProviders = <String>[
  'edge_tts',
  'mock',
  'elevenlabs',
  'piper',
  'kokoro_onnx',
];

@immutable
class AudioProviderInfo {
  const AudioProviderInfo({
    required this.providerId,
    required this.label,
    this.installed = false,
    this.isPaid = false,
    this.isLocal = false,
    this.isDefault = false,
    this.supportsRatePitch = false,
  });

  final String providerId;
  final String label;
  final bool installed;
  final bool isPaid;
  final bool isLocal;
  final bool isDefault;
  final bool supportsRatePitch;

  factory AudioProviderInfo.fromJson(Map<String, dynamic> json) {
    return AudioProviderInfo(
      providerId: (json['provider_id'] ?? '').toString(),
      label: (json['label'] ?? json['provider_id'] ?? '').toString(),
      installed: json['installed'] == true,
      isPaid: json['is_paid'] == true,
      isLocal: json['is_local'] == true,
      isDefault: json['is_default'] == true,
      supportsRatePitch: json['supports_rate_pitch'] == true,
    );
  }
}

@immutable
class SfxEvent {
  const SfxEvent({
    required this.id,
    required this.projectId,
    required this.sceneNumber,
    required this.filePath,
    this.originalFilename,
    this.category = 'custom',
    this.label,
    this.startSeconds = 0.0,
    this.volume = 0.6,
    this.fadeInSec = 0.0,
    this.fadeOutSec = 0.0,
  });

  final int id;
  final String projectId;
  final int sceneNumber;
  final String filePath;
  final String? originalFilename;
  final String category;
  final String? label;
  final double startSeconds;
  final double volume;
  final double fadeInSec;
  final double fadeOutSec;

  String get filename {
    final parts = filePath.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return parts.isEmpty ? (originalFilename ?? filePath) : parts.last;
  }

  factory SfxEvent.fromJson(Map<String, dynamic> json) {
    int toInt(dynamic v, {int fallback = 0}) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? fallback;
    double toDouble(dynamic v, {double fallback = 0.0}) => v is num
        ? v.toDouble()
        : double.tryParse(v?.toString() ?? '') ?? fallback;
    String? optStr(dynamic v) {
      final t = v?.toString().trim();
      return (t == null || t.isEmpty) ? null : t;
    }

    return SfxEvent(
      id: toInt(json['id']),
      projectId: (json['project_id'] ?? '').toString(),
      sceneNumber: toInt(json['scene_number'], fallback: 1),
      filePath: (json['file_path'] ?? '').toString(),
      originalFilename: optStr(json['original_filename']),
      category: (json['category'] ?? 'custom').toString(),
      label: optStr(json['label']),
      startSeconds: toDouble(json['start_seconds']),
      volume: toDouble(json['volume'], fallback: 0.6),
      fadeInSec: toDouble(json['fade_in_sec']),
      fadeOutSec: toDouble(json['fade_out_sec']),
    );
  }
}

@immutable
class AudioLicenseRecord {
  const AudioLicenseRecord({
    required this.id,
    required this.projectId,
    required this.mediaRole,
    this.filePath,
    this.originalFilename,
    this.source,
    this.creator,
    this.licenseType = 'unknown',
    this.usageRestrictions,
    this.attributionText,
  });

  final int id;
  final String projectId;
  final String mediaRole;
  final String? filePath;
  final String? originalFilename;
  final String? source;
  final String? creator;
  final String licenseType;
  final String? usageRestrictions;
  final String? attributionText;

  factory AudioLicenseRecord.fromJson(Map<String, dynamic> json) {
    int toInt(dynamic v) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? 0;
    String? optStr(dynamic v) {
      final t = v?.toString().trim();
      return (t == null || t.isEmpty) ? null : t;
    }

    return AudioLicenseRecord(
      id: toInt(json['id']),
      projectId: (json['project_id'] ?? '').toString(),
      mediaRole: (json['media_role'] ?? 'other').toString(),
      filePath: optStr(json['file_path']),
      originalFilename: optStr(json['original_filename']),
      source: optStr(json['source']),
      creator: optStr(json['creator']),
      licenseType: optStr(json['license_type']) ?? 'unknown',
      usageRestrictions: optStr(json['usage_restrictions']),
      attributionText: optStr(json['attribution_text']),
    );
  }
}

// ===========================================================================
// Milestone F Models — Subtitles, Export Settings & Validation
// ===========================================================================

const List<String> kExportResolutions = <String>[
  '1280x720',
  '1920x1080',
  '720x1280',
  '1080x1920',
  '960x960',
  '1080x1080',
];

const List<int> kExportFpsOptions = <int>[24, 30, 60];

const List<String> kExportAudioBitrates = <String>[
  '96k',
  '128k',
  '192k',
  '256k',
];

const List<String> kSubtitleModes = <String>[
  'none',
  'burn_in',
  'soft_sub',
];

@immutable
class SubtitleCue {
  const SubtitleCue({
    required this.id,
    required this.projectId,
    required this.sceneNumber,
    required this.cueIndex,
    required this.startSeconds,
    required this.endSeconds,
    required this.text,
    this.speaker,
    this.position = 'bottom',
  });

  final int id;
  final String projectId;
  final int sceneNumber;
  final int cueIndex;
  final double startSeconds;
  final double endSeconds;
  final String? speaker;
  final String text;
  final String position;

  factory SubtitleCue.fromJson(Map<String, dynamic> json) {
    int toInt(dynamic v, {int fallback = 0}) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? fallback;
    double toDouble(dynamic v, {double fallback = 0.0}) => v is num
        ? v.toDouble()
        : double.tryParse(v?.toString() ?? '') ?? fallback;
    final spk = json['speaker']?.toString().trim();

    return SubtitleCue(
      id: toInt(json['id']),
      projectId: (json['project_id'] ?? '').toString(),
      sceneNumber: toInt(json['scene_number'], fallback: 1),
      cueIndex: toInt(json['cue_index'], fallback: 1),
      startSeconds: toDouble(json['start_seconds']),
      endSeconds: toDouble(json['end_seconds'], fallback: 0.5),
      speaker: (spk == null || spk.isEmpty) ? null : spk,
      text: (json['text'] ?? '').toString(),
      position: (json['position'] ?? 'bottom').toString(),
    );
  }
}

@immutable
class ExportValidationResult {
  const ExportValidationResult({
    required this.passed,
    this.fileExists = false,
    this.sizeBytes = 0,
    this.durationSeconds,
    this.avDriftSeconds,
    this.subtitleStreams = 0,
    this.decodeCheck = 'skipped',
    this.errors = const <String>[],
    this.warnings = const <String>[],
  });

  final bool passed;
  final bool fileExists;
  final int sizeBytes;
  final double? durationSeconds;
  final double? avDriftSeconds;
  final int subtitleStreams;
  final String decodeCheck;
  final List<String> errors;
  final List<String> warnings;

  factory ExportValidationResult.fromJson(Map<String, dynamic> json) {
    List<String> strList(dynamic raw) => raw is List
        ? raw.map((e) => e.toString()).where((e) => e.isNotEmpty).toList()
        : const <String>[];
    double? optDouble(dynamic v) =>
        v is num ? v.toDouble() : double.tryParse(v?.toString() ?? '');
    int toInt(dynamic v) => v is int
        ? v
        : v is num
            ? v.toInt()
            : int.tryParse(v?.toString() ?? '') ?? 0;

    return ExportValidationResult(
      passed: json['passed'] == true,
      fileExists: json['file_exists'] == true,
      sizeBytes: toInt(json['size_bytes']),
      durationSeconds: optDouble(json['duration_seconds']),
      avDriftSeconds: optDouble(json['av_drift_seconds']),
      subtitleStreams: toInt(json['subtitle_streams']),
      decodeCheck: (json['decode_check'] ?? 'skipped').toString(),
      errors: strList(json['errors']),
      warnings: strList(json['warnings']),
    );
  }
}

// ===========================================================================
// Milestone H Models — Unified Provider Registry & Health Pings
// ===========================================================================

@immutable
class ProviderDescriptor {
  const ProviderDescriptor({
    required this.id,
    required this.domain,
    required this.label,
    this.isPaid = false,
    this.isLocal = false,
    this.available = false,
    this.requiresKey = false,
    this.fallbackId,
    this.notes = '',
  });

  final String id;
  final String domain;
  final String label;
  final bool isPaid;
  final bool isLocal;
  final bool available;
  final bool requiresKey;
  final String? fallbackId;
  final String notes;

  factory ProviderDescriptor.fromJson(Map<String, dynamic> json) {
    final fb = json['fallback_id']?.toString().trim();
    return ProviderDescriptor(
      id: (json['id'] ?? '').toString(),
      domain: (json['domain'] ?? '').toString(),
      label: (json['label'] ?? json['id'] ?? '').toString(),
      isPaid: json['is_paid'] == true,
      isLocal: json['is_local'] == true,
      available: json['available'] == true,
      requiresKey: json['requires_key'] == true,
      fallbackId: (fb == null || fb.isEmpty) ? null : fb,
      notes: (json['notes'] ?? '').toString(),
    );
  }
}

@immutable
class ProviderPingResult {
  const ProviderPingResult({
    required this.providerId,
    required this.available,
    required this.status,
    required this.latencyMs,
    required this.message,
  });

  final String providerId;
  final bool available;
  final String status;
  final double latencyMs;
  final String message;

  factory ProviderPingResult.fromJson(Map<String, dynamic> json) {
    return ProviderPingResult(
      providerId: (json['provider_id'] ?? '').toString(),
      available: json['available'] == true,
      status: (json['status'] ?? 'unknown').toString(),
      latencyMs: json['latency_ms'] is num
          ? (json['latency_ms'] as num).toDouble()
          : 0.0,
      message: (json['message'] ?? '').toString(),
    );
  }
}

// ===========================================================================
// Stage 5 Models — Scene Character Memory & Video Prepare Preview
// ===========================================================================

const List<String> kVideoGenerationModes = <String>[
  'image_to_video',
  'text_to_video',
  'character_guided',
];

const List<String> kVideoPrepareProviders = <String>[
  'ffmpeg',
  'mock',
  'runway',
  'veo',
];

const List<String> kRunwayModels = <String>[
  'gen4_turbo',
  'gen4.5',
];

int? _optIntSafe(dynamic v) {
  if (v is int) return v;
  if (v is num) return v.toInt();
  return int.tryParse(v?.toString() ?? '');
}

String? _optStrSafe(dynamic v) {
  final t = v?.toString().trim();
  return (t == null || t.isEmpty) ? null : t;
}

@immutable
class SceneCharacterAssignment {
  const SceneCharacterAssignment({
    required this.id,
    required this.projectId,
    required this.sceneId,
    required this.characterId,
    required this.characterName,
    this.outfitId,
    this.consistencyOverride,
    this.appearanceOverride,
    this.sortOrder = 0,
    this.consistencyMode = 'locked',
    this.resolvedOutfitId,
    this.resolvedOutfitName,
    this.resolvedOutfitDescription,
    this.referenceCount = 0,
  });

  final int id;
  final String projectId;
  final int sceneId;
  final int characterId;
  final String characterName;
  final int? outfitId;
  final String? consistencyOverride;
  final String? appearanceOverride;
  final int sortOrder;
  final String consistencyMode;
  final int? resolvedOutfitId;
  final String? resolvedOutfitName;
  final String? resolvedOutfitDescription;
  final int referenceCount;

  factory SceneCharacterAssignment.fromJson(Map<String, dynamic> json) {
    return SceneCharacterAssignment(
      id: _optIntSafe(json['id']) ?? 0,
      projectId: (json['project_id'] ?? '').toString(),
      sceneId: _optIntSafe(json['scene_id']) ?? 0,
      characterId: _optIntSafe(json['character_id']) ?? 0,
      characterName: (json['character_name'] ?? 'Character').toString(),
      outfitId: _optIntSafe(json['outfit_id']),
      consistencyOverride: _optStrSafe(json['consistency_override']),
      appearanceOverride: _optStrSafe(json['appearance_override']),
      sortOrder: _optIntSafe(json['sort_order']) ?? 0,
      consistencyMode: _optStrSafe(json['consistency_mode']) ?? 'locked',
      resolvedOutfitId: _optIntSafe(json['resolved_outfit_id']),
      resolvedOutfitName: _optStrSafe(json['resolved_outfit_name']),
      resolvedOutfitDescription:
          _optStrSafe(json['resolved_outfit_description']),
      referenceCount: _optIntSafe(json['reference_count']) ?? 0,
    );
  }
}

@immutable
class CharacterSuggestion {
  const CharacterSuggestion({
    required this.characterId,
    required this.name,
    this.characterRole,
    this.matchCount = 0,
    this.alreadyAssigned = false,
    this.reason = '',
  });

  final int characterId;
  final String name;
  final String? characterRole;
  final int matchCount;
  final bool alreadyAssigned;
  final String reason;

  factory CharacterSuggestion.fromJson(Map<String, dynamic> json) {
    return CharacterSuggestion(
      characterId: _optIntSafe(json['character_id']) ?? 0,
      name: (json['name'] ?? '').toString(),
      characterRole: _optStrSafe(json['character_role']),
      matchCount: _optIntSafe(json['match_count']) ?? 0,
      alreadyAssigned: json['already_assigned'] == true,
      reason: (json['reason'] ?? '').toString(),
    );
  }
}

@immutable
class SceneReferenceImageEntry {
  const SceneReferenceImageEntry({
    required this.characterId,
    required this.characterName,
    required this.refId,
    required this.imagePath,
    this.label,
    this.category = 'custom',
    this.isPrimary = false,
    this.matchesAssignedOutfit = false,
  });

  final int characterId;
  final String characterName;
  final int refId;
  final String imagePath;
  final String? label;
  final String category;
  final bool isPrimary;
  final bool matchesAssignedOutfit;

  String get filename {
    final parts = imagePath.split(RegExp(r'[/\\]')).where((s) => s.isNotEmpty);
    return parts.isEmpty ? imagePath : parts.last;
  }

  factory SceneReferenceImageEntry.fromJson(Map<String, dynamic> json) {
    return SceneReferenceImageEntry(
      characterId: _optIntSafe(json['character_id']) ?? 0,
      characterName: (json['character_name'] ?? '').toString(),
      refId: _optIntSafe(json['ref_id']) ?? 0,
      imagePath: (json['image_path'] ?? '').toString(),
      label: _optStrSafe(json['label']),
      category: _optStrSafe(json['category']) ?? 'custom',
      isPrimary: json['is_primary'] == true,
      matchesAssignedOutfit: json['matches_assigned_outfit'] == true,
    );
  }
}

@immutable
class SceneReferenceBundle {
  const SceneReferenceBundle({
    required this.sceneId,
    this.sceneNumber,
    required this.promptText,
    this.referenceImages = const <SceneReferenceImageEntry>[],
    this.warnings = const <String>[],
    this.note = '',
  });

  final int sceneId;
  final int? sceneNumber;
  final String promptText;
  final List<SceneReferenceImageEntry> referenceImages;
  final List<String> warnings;
  final String note;

  factory SceneReferenceBundle.fromJson(Map<String, dynamic> json) {
    final rawRefs = json['reference_images'];
    final rawWarnings = json['warnings'];
    return SceneReferenceBundle(
      sceneId: _optIntSafe(json['scene_id']) ?? 0,
      sceneNumber: _optIntSafe(json['scene_number']),
      promptText: (json['prompt_text'] ?? '').toString(),
      referenceImages: rawRefs is List
          ? rawRefs
              .whereType<Map<String, dynamic>>()
              .map(SceneReferenceImageEntry.fromJson)
              .toList()
          : const <SceneReferenceImageEntry>[],
      warnings: rawWarnings is List
          ? rawWarnings.map((e) => e.toString()).toList()
          : const <String>[],
      note: (json['note'] ?? '').toString(),
    );
  }
}

@immutable
class VideoCapabilities {
  const VideoCapabilities({
    this.supportsTextToVideo = false,
    this.supportsImageToVideo = false,
    this.supportsMultiReference = false,
    this.maxReferenceImages = 0,
    this.supportsCharacterIdentity = false,
    this.supportsMultipleCharacters = false,
    this.supportsNegativePrompt = false,
    this.supportsDuration = false,
    this.supportsAspectRatio = false,
    this.supportsAsyncJobs = false,
    this.supportsCancellation = false,
    this.supportedResolutions = const <String>[],
    this.supportsNativeAudio = false,
    this.supportsLastFrame = false,
    this.referenceForcesDuration,
  });

  final bool supportsTextToVideo;
  final bool supportsImageToVideo;
  final bool supportsMultiReference;
  final int maxReferenceImages;
  final bool supportsCharacterIdentity;
  final bool supportsMultipleCharacters;
  final bool supportsNegativePrompt;
  final bool supportsDuration;
  final bool supportsAspectRatio;
  final bool supportsAsyncJobs;
  final bool supportsCancellation;
  final List<String> supportedResolutions;
  final bool supportsNativeAudio;
  final bool supportsLastFrame;
  final int? referenceForcesDuration;

  factory VideoCapabilities.fromJson(Map<String, dynamic> json) {
    final rawRes = json['supported_resolutions'];
    return VideoCapabilities(
      supportsTextToVideo: json['supports_text_to_video'] == true,
      supportsImageToVideo: json['supports_image_to_video'] == true,
      supportsMultiReference: json['supports_multi_reference'] == true,
      maxReferenceImages: _optIntSafe(json['max_reference_images']) ?? 0,
      supportsCharacterIdentity: json['supports_character_identity'] == true,
      supportsMultipleCharacters: json['supports_multiple_characters'] == true,
      supportsNegativePrompt: json['supports_negative_prompt'] == true,
      supportsDuration: json['supports_duration'] == true,
      supportsAspectRatio: json['supports_aspect_ratio'] == true,
      supportsAsyncJobs: json['supports_async_jobs'] == true,
      supportsCancellation: json['supports_cancellation'] == true,
      supportedResolutions: rawRes is List
          ? rawRes
              .map((e) => e?.toString().trim() ?? '')
              .where((s) => s.isNotEmpty)
              .toList()
          : const <String>[],
      supportsNativeAudio: json['supports_native_audio'] == true,
      supportsLastFrame: json['supports_last_frame'] == true,
      referenceForcesDuration: _optIntSafe(json['reference_forces_duration']),
    );
  }
}

@immutable
class VideoPrepareValidation {
  const VideoPrepareValidation({
    required this.valid,
    this.errors = const <String>[],
    this.warnings = const <String>[],
    this.fallbackSuggestion,
  });

  final bool valid;
  final List<String> errors;
  final List<String> warnings;
  final String? fallbackSuggestion;

  factory VideoPrepareValidation.fromJson(Map<String, dynamic> json) {
    final rawErrors = json['errors'];
    final rawWarnings = json['warnings'];
    return VideoPrepareValidation(
      valid: json['valid'] == true,
      errors: rawErrors is List
          ? rawErrors.map((e) => e.toString()).toList()
          : const <String>[],
      warnings: rawWarnings is List
          ? rawWarnings.map((e) => e.toString()).toList()
          : const <String>[],
      fallbackSuggestion: _optStrSafe(json['fallback_suggestion']),
    );
  }
}

@immutable
class VideoPrepareResult {
  const VideoPrepareResult({
    required this.sceneId,
    required this.providerId,
    this.model,
    required this.capabilities,
    required this.validation,
    this.promptText = '',
    this.compiledPrompt = '',
    this.promptOverrideUsed = false,
    this.referenceImagePaths = const <String>[],
    this.estimatedCostUsd = 0.0,
    this.requiresPaidApproval = false,
    this.offlineMode = false,
    this.blockedByOffline = false,
    this.blockedByProductionMode = false,
    this.wouldExceedBudget = false,
  });

  final int sceneId;
  final String providerId;
  final String? model;
  final VideoCapabilities capabilities;
  final VideoPrepareValidation validation;
  final String promptText;
  final String compiledPrompt;
  final bool promptOverrideUsed;
  final List<String> referenceImagePaths;
  final double estimatedCostUsd;
  final bool requiresPaidApproval;
  final bool offlineMode;
  final bool blockedByOffline;
  final bool blockedByProductionMode;
  final bool wouldExceedBudget;

  factory VideoPrepareResult.fromJson(Map<String, dynamic> json) {
    final capsRaw = json['capabilities'];
    final valRaw = json['validation'];
    final reqRaw = json['request_preview'];
    final reqMap = reqRaw is Map<String, dynamic> ? reqRaw : const <String, dynamic>{};
    final rawRefs = reqMap['reference_image_paths'];
    final promptTxt = (reqMap['prompt_text'] ?? '').toString();
    return VideoPrepareResult(
      sceneId: _optIntSafe(json['scene_id']) ?? 0,
      providerId: (json['provider_id'] ?? 'ffmpeg').toString(),
      model: _optStrSafe(json['model']),
      capabilities: VideoCapabilities.fromJson(
        capsRaw is Map<String, dynamic> ? capsRaw : const <String, dynamic>{},
      ),
      validation: VideoPrepareValidation.fromJson(
        valRaw is Map<String, dynamic> ? valRaw : const <String, dynamic>{},
      ),
      promptText: promptTxt,
      compiledPrompt: (json['compiled_prompt'] ?? promptTxt).toString(),
      promptOverrideUsed: json['prompt_override_used'] == true,
      referenceImagePaths: rawRefs is List
          ? rawRefs.map((e) => e.toString()).toList()
          : const <String>[],
      estimatedCostUsd: json['estimated_cost_usd'] is num
          ? (json['estimated_cost_usd'] as num).toDouble()
          : 0.0,
      requiresPaidApproval: json['requires_paid_approval'] == true,
      offlineMode: json['offline_mode'] == true,
      blockedByOffline: json['blocked_by_offline'] == true,
      blockedByProductionMode: json['blocked_by_production_mode'] == true,
      wouldExceedBudget: json['would_exceed_budget'] == true,
    );
  }
}

@immutable
class StagedClipInfo {
  const StagedClipInfo({
    required this.exists,
    required this.sceneNumber,
    this.filename,
    this.sizeBytes = 0,
    this.provider,
    this.model,
    this.estimatedCostUsd = 0.0,
    this.durationSeconds,
    this.taskId,
    this.createdAt,
  });

  final bool exists;
  final int sceneNumber;
  final String? filename;
  final int sizeBytes;
  final String? provider;
  final String? model;
  final double estimatedCostUsd;
  final double? durationSeconds;
  final String? taskId;
  final String? createdAt;

  factory StagedClipInfo.fromJson(Map<String, dynamic> json) {
    return StagedClipInfo(
      exists: json['exists'] == true,
      sceneNumber: _optIntSafe(json['scene_number']) ?? 0,
      filename: _optStrSafe(json['filename']),
      sizeBytes: _optIntSafe(json['size_bytes']) ?? 0,
      provider: _optStrSafe(json['provider']),
      model: _optStrSafe(json['model']),
      estimatedCostUsd: json['estimated_cost_usd'] is num
          ? (json['estimated_cost_usd'] as num).toDouble()
          : 0.0,
      durationSeconds: json['duration_seconds'] is num
          ? (json['duration_seconds'] as num).toDouble()
          : null,
      taskId: _optStrSafe(json['task_id']),
      createdAt: _optStrSafe(json['created_at']),
    );
  }
}
