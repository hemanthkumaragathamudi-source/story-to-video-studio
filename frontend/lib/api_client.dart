import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import 'models.dart';

class ApiException implements Exception {
  const ApiException(
    this.message, {
    this.statusCode,
    this.code,
    this.estimate,
  });

  final String message;
  final int? statusCode;
  final String? code;
  final Map<String, dynamic>? estimate;

  bool get isApprovalRequired =>
      statusCode == 402 &&
      (code == 'approval_required' || code == 'budget_exceeded');

  bool get isBudgetExceeded => statusCode == 402 && code == 'budget_exceeded';

  @override
  String toString() => message;
}

const String kDefaultBackendUrl = String.fromEnvironment(
  'STUDIO_BACKEND_URL',
  defaultValue: 'http://127.0.0.1:8000',
);

/// Validates and normalizes an http/https backend base URL (strips trailing '/').
/// Returns the normalized URL on success, or throws [FormatException].
String normalizeBackendUrl(String raw) {
  final trimmed = raw.trim().replaceAll(RegExp(r'/+$'), '');
  if (trimmed.isEmpty) {
    throw const FormatException('Backend URL cannot be empty.');
  }
  if (trimmed.contains(RegExp(r'\s'))) {
    throw const FormatException('Backend URL cannot contain spaces.');
  }
  final uri = Uri.tryParse(trimmed);
  if (uri == null ||
      (uri.scheme != 'http' && uri.scheme != 'https') ||
      uri.host.isEmpty) {
    throw const FormatException(
      'Enter a valid http:// or https:// URL (e.g. http://127.0.0.1:8000).',
    );
  }
  return trimmed;
}

/// Returns a human-readable validation error for [raw], or null if valid.
String? validateBackendUrl(String raw) {
  try {
    normalizeBackendUrl(raw);
    return null;
  } on FormatException catch (e) {
    return e.message;
  }
}

class ProjectCacheInfo {
  const ProjectCacheInfo({
    required this.projectId,
    required this.thumbsFiles,
    required this.thumbsBytes,
    required this.exportCacheFiles,
    required this.exportCacheBytes,
    required this.totalBytes,
    required this.activeJobsCount,
  });

  final String projectId;
  final int thumbsFiles;
  final int thumbsBytes;
  final int exportCacheFiles;
  final int exportCacheBytes;
  final int totalBytes;
  final int activeJobsCount;

  factory ProjectCacheInfo.fromJson(Map<String, dynamic> json) {
    int readInt(String k) {
      final v = json[k];
      if (v is int) return v;
      if (v is num) return v.toInt();
      return int.tryParse(v?.toString() ?? '') ?? 0;
    }

    return ProjectCacheInfo(
      projectId: (json['project_id'] ?? '').toString(),
      thumbsFiles: readInt('thumbs_files'),
      thumbsBytes: readInt('thumbs_bytes'),
      exportCacheFiles: readInt('export_cache_files'),
      exportCacheBytes: readInt('export_cache_bytes'),
      totalBytes: readInt('total_bytes'),
      activeJobsCount: readInt('active_jobs_count'),
    );
  }
}

class CacheClearResult {
  const CacheClearResult({
    required this.projectId,
    required this.deletedFiles,
    required this.freedBytes,
    required this.remainingBytes,
    required this.skippedFiles,
  });

  final String projectId;
  final int deletedFiles;
  final int freedBytes;
  final int remainingBytes;
  final int skippedFiles;

  factory CacheClearResult.fromJson(Map<String, dynamic> json) {
    int readInt(String k) {
      final v = json[k];
      if (v is int) return v;
      if (v is num) return v.toInt();
      return int.tryParse(v?.toString() ?? '') ?? 0;
    }

    return CacheClearResult(
      projectId: (json['project_id'] ?? '').toString(),
      deletedFiles: readInt('deleted_files'),
      freedBytes: readInt('freed_bytes'),
      remainingBytes: readInt('remaining_bytes'),
      skippedFiles: readInt('skipped_files'),
    );
  }
}

class StudioApiClient {
  StudioApiClient({
    String baseUrl = kDefaultBackendUrl,
    http.Client? client,
  })  : baseUrl = baseUrl.trim().replaceAll(RegExp(r'/+$'), ''),
        _client = client ?? http.Client();

  final String baseUrl;
  final http.Client _client;

  Uri _endpoint(String path) => Uri.parse('$baseUrl$path');

  String _extractErrorDetail(http.Response response, String fallback) {
    String detail = response.body.trim();
    try {
      final parsed = jsonDecode(response.body);
      if (parsed is Map<String, dynamic> && parsed['detail'] != null) {
        detail = parsed['detail'].toString();
      }
    } catch (_) {
      // Keep raw response body if it is not JSON.
    }
    if (detail.isEmpty) {
      return fallback;
    }
    final capped = detail.length > 300 ? '${detail.substring(0, 300)}...' : detail;
    return 'HTTP ${response.statusCode}: $capped';
  }

  Future<HealthStatus> checkHealth() async {
    final now = DateTime.now();
    try {
      final response = await _client
          .get(_endpoint('/health'))
          .timeout(const Duration(seconds: 5));

      if (response.statusCode != 200) {
        return HealthStatus(
          isOnline: false,
          status: 'error',
          providerMode: 'unknown',
          checkedAt: now,
          errorMessage:
              'HTTP ${response.statusCode}: ${response.reasonPhrase ?? 'Unexpected response'}',
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        return HealthStatus(
          isOnline: false,
          status: 'error',
          providerMode: 'unknown',
          checkedAt: now,
          errorMessage: 'Invalid JSON response from /health.',
        );
      }

      final status = (decoded['status'] ?? 'unknown').toString();
      final mode = (decoded['provider_mode'] ?? decoded['mode'] ?? 'unknown')
          .toString();

      return HealthStatus(
        isOnline: status.toLowerCase() == 'ok',
        status: status,
        providerMode: mode,
        checkedAt: now,
        errorMessage: status.toLowerCase() == 'ok'
            ? null
            : 'Backend reported status: $status',
      );
    } on TimeoutException {
      return HealthStatus(
        isOnline: false,
        status: 'offline',
        providerMode: 'unknown',
        checkedAt: now,
        errorMessage: 'Connection timed out reaching $baseUrl/health.',
      );
    } on FormatException catch (e) {
      return HealthStatus(
        isOnline: false,
        status: 'error',
        providerMode: 'unknown',
        checkedAt: now,
        errorMessage: 'Malformed /health response: ${e.message}',
      );
    } catch (e) {
      return HealthStatus(
        isOnline: false,
        status: 'offline',
        providerMode: 'unknown',
        checkedAt: now,
        errorMessage: 'Unable to reach backend at $baseUrl ($e).',
      );
    }
  }

  Future<List<StudioProject>> listProjects() async {
    try {
      final response = await _client
          .get(_endpoint('/projects'))
          .timeout(const Duration(seconds: 10));

      if (response.statusCode != 200) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to load projects (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! List) {
        throw const ApiException('Unexpected non-list response from /projects.');
      }

      return decoded
          .whereType<Map<String, dynamic>>()
          .map(StudioProject.fromJson)
          .toList();
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Loading projects timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /projects: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to load projects: $e');
    }
  }

  Future<StudioProject> createProject({
    required String projectId,
    required String title,
    String style = 'anime',
  }) async {
    try {
      final response = await _client
          .post(
            _endpoint('/projects'),
            headers: const <String, String>{'Content-Type': 'application/json'},
            body: jsonEncode(<String, String>{
              'project_id': projectId,
              'title': title,
              'style': style,
            }),
          )
          .timeout(const Duration(seconds: 10));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to create project (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException('Unexpected non-object response from /projects.');
      }

      return StudioProject.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Creating project timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /projects: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to create project: $e');
    }
  }

  Future<UploadResult> uploadFile({
    required String projectId,
    required String filename,
    required String? filePath,
    required Future<Uint8List> Function() readBytes,
  }) async {
    final uri = _endpoint('/projects/${Uri.encodeComponent(projectId)}/upload');
    final request = http.MultipartRequest('POST', uri);

    try {
      if (filePath != null && filePath.isNotEmpty) {
        request.files.add(
          await http.MultipartFile.fromPath(
            'file',
            filePath,
            filename: filename,
          ),
        );
      } else {
        final bytes = await readBytes();
        request.files.add(
          http.MultipartFile.fromBytes(
            'file',
            bytes,
            filename: filename,
          ),
        );
      }

      final streamed = await _client
          .send(request)
          .timeout(const Duration(seconds: 60));
      final response = await http.Response.fromStream(streamed);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Upload failed with HTTP ${response.statusCode}.',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException('Unexpected non-object JSON response.');
      }

      return UploadResult.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Upload timed out after 60 seconds.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON returned by backend: ${e.message}');
    } catch (e) {
      throw ApiException('Upload failed: $e');
    }
  }

  Future<Map<String, dynamic>> getSplitImpact(String projectId) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/split/impact',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to check story re-split impact.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! Map<String, dynamic>) {
      throw const ApiException('Unexpected response from /split/impact.');
    }
    return decoded;
  }

  Future<SplitResult> splitStoryIntoScenes({
    required String projectId,
    String? filename,
    String? geminiKey,
    String? groqKey,
    bool? confirmReplace,
  }) async {
    final trimmedFilename = filename?.trim();
    final body = <String, dynamic>{
      if (trimmedFilename != null && trimmedFilename.isNotEmpty)
        'filename': trimmedFilename,
      'confirm_replace': ?confirmReplace,
    };

    final headers = <String, String>{'Content-Type': 'application/json'};
    final cleanGemini = geminiKey?.trim();
    final cleanGroq = groqKey?.trim();
    if (cleanGemini != null && cleanGemini.isNotEmpty) {
      headers['X-Gemini-Key'] = cleanGemini;
    }
    if (cleanGroq != null && cleanGroq.isNotEmpty) {
      headers['X-Groq-Key'] = cleanGroq;
    }

    try {
      final response = await _client
          .post(
            _endpoint('/projects/${Uri.encodeComponent(projectId)}/split'),
            headers: headers,
            body: jsonEncode(body),
          )
          .timeout(const Duration(seconds: 60));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to generate scenes (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException('Unexpected non-object response from /split.');
      }

      return SplitResult.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Generating scenes timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /split: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to generate scenes: $e');
    }
  }

  Future<List<Scene>> getProjectScenes(String projectId) async {
    try {
      final response = await _client
          .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/scenes'))
          .timeout(const Duration(seconds: 10));

      if (response.statusCode != 200) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to load scenes (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! List) {
        throw const ApiException('Unexpected non-list response from /scenes.');
      }

      return decoded
          .whereType<Map<String, dynamic>>()
          .map(Scene.fromJson)
          .toList();
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Loading scenes timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /scenes: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to load scenes: $e');
    }
  }

  String keyframeUrl(String projectId, String filename, {int? version}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/keyframes/${Uri.encodeComponent(filename)}';
    if (version == null) {
      return base;
    }
    return '$base?v=$version';
  }

  Future<List<Character>> listCharacters(String projectId) async {
    try {
      final response = await _client
          .get(
            _endpoint('/projects/${Uri.encodeComponent(projectId)}/characters'),
          )
          .timeout(const Duration(seconds: 10));

      if (response.statusCode != 200) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to load characters (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! List) {
        throw const ApiException(
          'Unexpected non-list response from /characters.',
        );
      }

      return decoded
          .whereType<Map<String, dynamic>>()
          .map(Character.fromJson)
          .toList();
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Loading characters timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /characters: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to load characters: $e');
    }
  }

  Future<Character> addCharacter({
    required String projectId,
    required String name,
    required String description,
    String? voicePreset,
    String? voiceRate,
    String? voicePitch,
    String? voiceLanguage,
    String? voiceProvider,
    String? referenceImagePath,
    String? bodyType,
    String? height,
    String? hair,
    String? outfit,
    String? artStyle,
    String? accessories,
    String? personality,
    String? facialFeatures,
    String? eyeColor,
    String? characterRole,
    String? consistencyMode,
    String? consistencyInstructions,
  }) async {
    String? cleanOpt(String? v) {
      final t = v?.trim();
      return (t == null || t.isEmpty) ? null : t;
    }

    try {
      final response = await _client
          .post(
            _endpoint('/projects/${Uri.encodeComponent(projectId)}/characters'),
            headers: const <String, String>{'Content-Type': 'application/json'},
            body: jsonEncode(<String, dynamic>{
              'name': name,
              'description': description,
              'voice_preset': cleanOpt(voicePreset),
              'voice_rate': ?cleanOpt(voiceRate),
              'voice_pitch': ?cleanOpt(voicePitch),
              'voice_language': ?cleanOpt(voiceLanguage),
              'voice_provider': ?cleanOpt(voiceProvider),
              'reference_image_path': cleanOpt(referenceImagePath),
              'body_type': cleanOpt(bodyType),
              'height': cleanOpt(height),
              'hair': cleanOpt(hair),
              'outfit': cleanOpt(outfit),
              'art_style': cleanOpt(artStyle),
              'accessories': cleanOpt(accessories),
              'personality': cleanOpt(personality),
              'facial_features': cleanOpt(facialFeatures),
              'eye_color': cleanOpt(eyeColor),
              'character_role': cleanOpt(characterRole),
              'consistency_mode': ?cleanOpt(consistencyMode),
              'consistency_instructions': cleanOpt(consistencyInstructions),
            }),
          )
          .timeout(const Duration(seconds: 10));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to add character (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /characters.',
        );
      }

      return Character.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Adding character timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /characters: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to add character: $e');
    }
  }

  Future<Character> updateCharacter({
    required String projectId,
    required int characterId,
    required Map<String, dynamic> updates,
  }) async {
    try {
      final response = await _client
          .patch(
            _endpoint(
              '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId',
            ),
            headers: const <String, String>{'Content-Type': 'application/json'},
            body: jsonEncode(updates),
          )
          .timeout(const Duration(seconds: 10));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to update character (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /characters.',
        );
      }

      return Character.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Updating character timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /characters: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to update character: $e');
    }
  }

  String characterReferenceUrl(
    String projectId,
    String filename, {
    int? version,
  }) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/characters/references/${Uri.encodeComponent(filename)}';
    if (version == null) {
      return base;
    }
    return '$base?v=$version';
  }

  String characterReferenceThumbUrl(
    String projectId,
    String filename, {
    int? version,
  }) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/characters/references/${Uri.encodeComponent(filename)}/thumb';
    if (version == null) {
      return base;
    }
    return '$base?v=$version';
  }

  Future<Character> uploadCharacterReference({
    required String projectId,
    required int characterId,
    required String filePath,
  }) async {
    final uri = _endpoint(
      '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/reference/upload',
    );
    final request = http.MultipartRequest('POST', uri);

    try {
      request.files.add(
        await http.MultipartFile.fromPath('file', filePath),
      );

      final streamed = await _client
          .send(request)
          .timeout(const Duration(seconds: 60));
      final response = await http.Response.fromStream(streamed);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to upload character reference (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /reference/upload.',
        );
      }

      return Character.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Uploading character reference timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /reference/upload: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to upload character reference: $e');
    }
  }

  Future<void> deleteCharacter({
    required String projectId,
    required int characterId,
  }) async {
    try {
      final response = await _client
          .delete(
            _endpoint(
              '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId',
            ),
          )
          .timeout(const Duration(seconds: 10));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to delete character (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Deleting character timed out.');
    } catch (e) {
      throw ApiException('Failed to delete character: $e');
    }
  }

  Future<List<TtsVoice>> getVoices({bool all = false, String? locale}) async {
    final queryParams = <String, String>{};
    if (all) {
      queryParams['all'] = 'true';
    }
    final cleanLocale = locale?.trim();
    if (cleanLocale != null && cleanLocale.isNotEmpty) {
      queryParams['locale'] = cleanLocale;
    }

    final uri = _endpoint('/audio/voices').replace(
      queryParameters: queryParams.isEmpty ? null : queryParams,
    );

    try {
      final response = await _client
          .get(uri)
          .timeout(const Duration(seconds: 15));

      if (response.statusCode != 200) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to load voices (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      final rawVoices = decoded is Map<String, dynamic>
          ? decoded['voices']
          : decoded;
      if (rawVoices is! List) {
        throw const ApiException(
          'Unexpected response format from /audio/voices.',
        );
      }

      return rawVoices
          .whereType<Map<String, dynamic>>()
          .map(TtsVoice.fromJson)
          .where((voice) => voice.id.isNotEmpty)
          .toList();
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Loading voices timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /audio/voices: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to load voices: $e');
    }
  }

  Future<List<TtsVoice>> listTtsVoices() => getVoices();

  Future<Uint8List> previewVoice(
    String voicePreset, {
    String? text,
    String? rate,
    String? pitch,
    String? provider,
  }) async {
    final trimmedText = text?.trim();
    final body = <String, dynamic>{
      'voice_preset': voicePreset,
      'text': (trimmedText == null || trimmedText.isEmpty) ? null : trimmedText,
      'rate': ?rate,
      'pitch': ?pitch,
      'provider': ?provider,
    };

    try {
      final response = await _client
          .post(
            _endpoint('/audio/preview'),
            headers: const <String, String>{'Content-Type': 'application/json'},
            body: jsonEncode(body),
          )
          .timeout(const Duration(seconds: 30));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to preview voice (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      return response.bodyBytes;
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Voice preview timed out.');
    } catch (e) {
      throw ApiException('Failed to preview voice: $e');
    }
  }

  Future<void> deleteScene({
    required String projectId,
    required int sceneNumber,
  }) async {
    try {
      final response = await _client
          .delete(
            _endpoint(
              '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber',
            ),
          )
          .timeout(const Duration(seconds: 15));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to delete scene (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Deleting scene timed out.');
    } catch (e) {
      throw ApiException('Failed to delete scene: $e');
    }
  }

  Future<Scene> generateSceneKeyframe({
    required String projectId,
    required int sceneNumber,
  }) async {
    try {
      final response = await _client
          .post(
            _endpoint(
              '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/keyframe',
            ),
          )
          .timeout(const Duration(seconds: 30));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to generate keyframe (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /keyframe.',
        );
      }

      return Scene.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Generating keyframe timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /keyframe: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to generate keyframe: $e');
    }
  }

  String clipUrl(String projectId, String filename, {int? version}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/clips/${Uri.encodeComponent(filename)}';
    if (version == null) {
      return base;
    }
    return '$base?v=$version';
  }

  String audioUrl(String projectId, String filename, {int? version}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/audio/${Uri.encodeComponent(filename)}';
    if (version == null) {
      return base;
    }
    return '$base?v=$version';
  }

  Future<Scene> uploadSceneKeyframe({
    required String projectId,
    required int sceneNumber,
    required String filePath,
  }) async {
    final uri = _endpoint(
      '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/keyframe/upload',
    );
    final request = http.MultipartRequest('POST', uri);

    try {
      request.files.add(
        await http.MultipartFile.fromPath('file', filePath),
      );

      final streamed = await _client
          .send(request)
          .timeout(const Duration(seconds: 60));
      final response = await http.Response.fromStream(streamed);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to upload keyframe (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /keyframe/upload.',
        );
      }

      return Scene.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Uploading keyframe timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /keyframe/upload: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to upload keyframe: $e');
    }
  }

  Future<AudioResult> generateSceneAudio({
    required String projectId,
    required int sceneNumber,
    String? elevenLabsKey,
  }) async {
    final headers = <String, String>{};
    final cleanKey = elevenLabsKey?.trim();
    if (cleanKey != null && cleanKey.isNotEmpty) {
      headers['X-ElevenLabs-Key'] = cleanKey;
    }

    try {
      final response = await _client
          .post(
            _endpoint(
              '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/audio',
            ),
            headers: headers.isEmpty ? null : headers,
          )
          .timeout(const Duration(seconds: 180));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to generate audio (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /audio.',
        );
      }

      return AudioResult.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Generating audio timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /audio: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to generate audio: $e');
    }
  }

  Future<bool> checkFfmpegAvailable() async {
    try {
      final response = await _client
          .get(_endpoint('/system/ffmpeg'))
          .timeout(const Duration(seconds: 5));

      if (response.statusCode != 200) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to check FFmpeg status (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /system/ffmpeg.',
        );
      }

      return decoded['ffmpeg_available'] == true;
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Checking FFmpeg availability timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /system/ffmpeg: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to check FFmpeg availability: $e');
    }
  }

  Future<RenderResult> renderSceneClip({
    required String projectId,
    required int sceneNumber,
    String? runwayKey,
    bool confirmPaid = false,
  }) async {
    final headers = <String, String>{};
    final cleanKey = runwayKey?.trim();
    if (cleanKey != null && cleanKey.isNotEmpty) {
      headers['X-Runway-Key'] = cleanKey;
    }
    if (confirmPaid) {
      headers['X-Confirm-Paid'] = 'true';
    }

    try {
      final response = await _client
          .post(
            _endpoint(
              '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/render',
            ),
            headers: headers.isEmpty ? null : headers,
          )
          .timeout(const Duration(seconds: 240));

      if (response.statusCode == 402) {
        String detail = 'Paid render requires explicit approval.';
        String? code;
        Map<String, dynamic>? estimate;
        try {
          final parsed = jsonDecode(response.body);
          if (parsed is Map<String, dynamic>) {
            detail = (parsed['detail'] ?? detail).toString();
            code = parsed['code']?.toString();
            if (parsed['estimate'] is Map<String, dynamic>) {
              estimate = parsed['estimate'] as Map<String, dynamic>;
            }
          }
        } catch (_) {}
        throw ApiException(
          detail,
          statusCode: 402,
          code: code,
          estimate: estimate,
        );
      }

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to render scene clip (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /render.',
        );
      }

      return RenderResult.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Rendering scene clip timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /render: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to render scene clip: $e');
    }
  }

  String exportUrl(String projectId, String filename, {int? version}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/exports/${Uri.encodeComponent(filename)}';
    if (version == null) {
      return base;
    }
    return '$base?v=$version';
  }

  Future<ExportResult> exportProjectVideo(String projectId) async {
    try {
      final response = await _client
          .post(
            _endpoint('/projects/${Uri.encodeComponent(projectId)}/export'),
          )
          .timeout(const Duration(seconds: 600));

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to export final video (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /export.',
        );
      }

      return ExportResult.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Exporting final video timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /export: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to export final video: $e');
    }
  }

  Future<PanelAnalyzeResult> analyzeManhwaPanel({
    required String projectId,
    required String filePath,
    String? geminiKey,
  }) async {
    final uri = _endpoint(
      '/projects/${Uri.encodeComponent(projectId)}/panels/analyze',
    );
    final request = http.MultipartRequest('POST', uri);
    final cleanKey = geminiKey?.trim();
    if (cleanKey != null && cleanKey.isNotEmpty) {
      request.headers['X-Gemini-Key'] = cleanKey;
    }

    try {
      request.files.add(
        await http.MultipartFile.fromPath('file', filePath),
      );

      final streamed = await _client
          .send(request)
          .timeout(const Duration(seconds: 120));
      final response = await http.Response.fromStream(streamed);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(
          _extractErrorDetail(
            response,
            'Failed to analyze panel (HTTP ${response.statusCode}).',
          ),
          statusCode: response.statusCode,
        );
      }

      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const ApiException(
          'Unexpected non-object response from /panels/analyze.',
        );
      }

      return PanelAnalyzeResult.fromJson(decoded);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const ApiException('Analyzing panel timed out.');
    } on FormatException catch (e) {
      throw ApiException('Invalid JSON from /panels/analyze: ${e.message}');
    } catch (e) {
      throw ApiException('Failed to analyze panel: $e');
    }
  }

  void dispose() {
    _client.close();
  }

  // =========================================================================
  // Milestone B API Methods — Workflow, Scene Mgmt, Shots, Jobs & Preview
  // =========================================================================

  Future<List<UploadResult>> listUploads(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/uploads'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load uploads.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /uploads.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(UploadResult.fromJson)
        .toList();
  }

  Future<StudioProject> uploadProjectMusic({
    required String projectId,
    required String filePath,
    double volume = 0.15,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint('/projects/${Uri.encodeComponent(projectId)}/music/upload'),
    );
    request.fields['volume'] = volume.toString();
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to upload music.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    return StudioProject.fromJson(decoded['project'] as Map<String, dynamic>);
  }

  Future<StudioProject> removeProjectMusic(String projectId) async {
    final response = await _client
        .delete(_endpoint('/projects/${Uri.encodeComponent(projectId)}/music'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to remove music.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    return StudioProject.fromJson(decoded['project'] as Map<String, dynamic>);
  }

  Future<Scene> createScene({
    required String projectId,
    required String title,
    String narration = '',
    String visualPrompt = '',
    String cameraAngle = 'medium shot',
    int durationSeconds = 5,
    List<int>? characterIds,
  }) async {
    final response = await _client
        .post(
          _endpoint('/projects/${Uri.encodeComponent(projectId)}/scenes'),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'title': title,
            'narration': narration,
            'visual_prompt': visualPrompt,
            'camera_angle': cameraAngle,
            'duration_seconds': durationSeconds,
            'character_ids': ?characterIds,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to create scene.'),
        statusCode: response.statusCode,
      );
    }
    return Scene.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Scene> updateScene({
    required String projectId,
    required int sceneNumber,
    required Map<String, dynamic> updates,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update scene.'),
        statusCode: response.statusCode,
      );
    }
    return Scene.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Scene> duplicateScene({
    required String projectId,
    required int sceneNumber,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/duplicate',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to duplicate scene.'),
        statusCode: response.statusCode,
      );
    }
    return Scene.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<List<Scene>> reorderScenes({
    required String projectId,
    required List<int> sceneNumbers,
  }) async {
    final response = await _client
        .post(
          _endpoint('/projects/${Uri.encodeComponent(projectId)}/scenes/reorder'),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{'scene_numbers': sceneNumbers}),
        )
        .timeout(const Duration(seconds: 30));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to reorder scenes.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as List<dynamic>;
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(Scene.fromJson)
        .toList();
  }

  Future<List<Shot>> listShots({
    required String projectId,
    required int sceneNumber,
  }) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/shots',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load shots.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as List<dynamic>;
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(Shot.fromJson)
        .toList();
  }

  Future<Shot> createShot({
    required String projectId,
    required int sceneNumber,
    String description = '',
    String cameraAngle = 'medium shot',
    String cameraMovement = 'zoom_in',
    double durationSeconds = 3.0,
    String? dialogueText,
    String transition = 'cut',
    Map<String, bool>? effects,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/shots',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'description': description,
            'camera_angle': cameraAngle,
            'camera_movement': cameraMovement,
            'duration_seconds': durationSeconds,
            'dialogue_text': dialogueText,
            'transition': transition,
            'effects': ?effects,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to create shot.'),
        statusCode: response.statusCode,
      );
    }
    return Shot.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Shot> updateShot({
    required String projectId,
    required int shotId,
    required Map<String, dynamic> updates,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update shot.'),
        statusCode: response.statusCode,
      );
    }
    return Shot.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<void> deleteShot({
    required String projectId,
    required int shotId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete shot.'),
        statusCode: response.statusCode,
      );
    }
  }

  Future<Shot> generateShotKeyframe({
    required String projectId,
    required int shotId,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId/keyframe',
          ),
        )
        .timeout(const Duration(seconds: 30));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to generate shot keyframe.'),
        statusCode: response.statusCode,
      );
    }
    return Shot.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Shot> uploadShotKeyframe({
    required String projectId,
    required int shotId,
    required String filePath,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint(
        '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId/keyframe/upload',
      ),
    );
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to upload shot keyframe.'),
        statusCode: response.statusCode,
      );
    }
    return Shot.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Shot> uploadShotSfx({
    required String projectId,
    required int shotId,
    required String filePath,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint(
        '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId/sfx/upload',
      ),
    );
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to upload shot SFX.'),
        statusCode: response.statusCode,
      );
    }
    return Shot.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Shot> renderShot({
    required String projectId,
    required int shotId,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId/render',
          ),
        )
        .timeout(const Duration(seconds: 180));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to render shot.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    final render = decoded['render'] as Map<String, dynamic>?;
    if (render != null && render['rendered'] != true) {
      throw ApiException(
        (render['message'] ?? 'Shot render failed.').toString(),
      );
    }
    return Shot.fromJson(decoded['shot'] as Map<String, dynamic>);
  }

  Future<StudioJob> enqueueJob({
    required String projectId,
    required String jobType,
    int? sceneNumber,
    List<int>? sceneNumbers,
    bool replaceSvg = false,
    String? elevenLabsKey,
    String? runwayKey,
  }) async {
    final headers = <String, String>{'Content-Type': 'application/json'};
    if (elevenLabsKey != null && elevenLabsKey.trim().isNotEmpty) {
      headers['X-ElevenLabs-Key'] = elevenLabsKey.trim();
    }
    if (runwayKey != null && runwayKey.trim().isNotEmpty) {
      headers['X-Runway-Key'] = runwayKey.trim();
    }
    final response = await _client
        .post(
          _endpoint('/projects/${Uri.encodeComponent(projectId)}/jobs'),
          headers: headers,
          body: jsonEncode(<String, dynamic>{
            'job_type': jobType,
            'scene_number': ?sceneNumber,
            'scene_numbers': ?sceneNumbers,
            'replace_svg': replaceSvg,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 202 && response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to enqueue job.'),
        statusCode: response.statusCode,
      );
    }
    return StudioJob.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<List<StudioJob>> listJobs(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/jobs'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load jobs.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as List<dynamic>;
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(StudioJob.fromJson)
        .toList();
  }

  Future<StudioJob> cancelJob(String jobId) async {
    final response = await _client
        .post(_endpoint('/jobs/${Uri.encodeComponent(jobId)}/cancel'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to cancel job.'),
        statusCode: response.statusCode,
      );
    }
    return StudioJob.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<StudioJob> retryJob(
    String jobId, {
    String? elevenLabsKey,
    String? runwayKey,
  }) async {
    final headers = <String, String>{};
    if (elevenLabsKey != null && elevenLabsKey.trim().isNotEmpty) {
      headers['X-ElevenLabs-Key'] = elevenLabsKey.trim();
    }
    if (runwayKey != null && runwayKey.trim().isNotEmpty) {
      headers['X-Runway-Key'] = runwayKey.trim();
    }
    final response = await _client
        .post(
          _endpoint('/jobs/${Uri.encodeComponent(jobId)}/retry'),
          headers: headers.isEmpty ? null : headers,
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to retry job.'),
        statusCode: response.statusCode,
      );
    }
    return StudioJob.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<ProjectReadiness> getReadiness(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/readiness'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load project readiness.'),
        statusCode: response.statusCode,
      );
    }
    return ProjectReadiness.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<void> openPreview({
    required String projectId,
    required String relativePath,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/preview/open',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, String>{'relative_path': relativePath}),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to open preview.'),
        statusCode: response.statusCode,
      );
    }
  }

  // =========================================================================
  // Milestone C API Methods — Documents, PDF, OCR, Story Analysis & Review
  // =========================================================================

  Future<OcrCapabilities> getOcrCapabilities() async {
    final response = await _client
        .get(_endpoint('/system/ocr'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to check OCR capabilities.'),
        statusCode: response.statusCode,
      );
    }
    return OcrCapabilities.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<Map<String, dynamic>> processDocument({
    required String projectId,
    required String filename,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/documents/${Uri.encodeComponent(filename)}/process',
          ),
        )
        .timeout(const Duration(seconds: 30));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to process document.'),
        statusCode: response.statusCode,
      );
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<List<DocumentPage>> listDocumentPages(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/pages'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load document pages.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as List<dynamic>;
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(DocumentPage.fromJson)
        .toList();
  }

  Future<DocumentPage> runPageOcr({
    required String projectId,
    required int pageId,
    String readingOrder = 'ltr',
    bool preferGemini = false,
    String? geminiKey,
  }) async {
    final headers = <String, String>{'Content-Type': 'application/json'};
    if (geminiKey != null && geminiKey.trim().isNotEmpty) {
      headers['X-Gemini-Key'] = geminiKey.trim();
    }
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/pages/$pageId/ocr',
          ),
          headers: headers,
          body: jsonEncode(<String, dynamic>{
            'reading_order': readingOrder,
            'prefer_gemini': preferGemini,
          }),
        )
        .timeout(const Duration(seconds: 120));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to run OCR on page.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    return DocumentPage.fromJson(decoded['page'] as Map<String, dynamic>);
  }

  Future<DocumentPage> updateDocumentPage({
    required String projectId,
    required int pageId,
    String? extractedText,
    String? readingOrder,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/pages/$pageId',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'extracted_text': ?extractedText,
            'reading_order': ?readingOrder,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update page text.'),
        statusCode: response.statusCode,
      );
    }
    return DocumentPage.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<Scene> convertPageToScene({
    required String projectId,
    required int pageId,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/pages/$pageId/to-scene',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to convert page to scene.'),
        statusCode: response.statusCode,
      );
    }
    return Scene.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<StoryAnalysisRecord> analyzeStory({
    required String projectId,
    String? filename,
    String? geminiKey,
    String? groqKey,
  }) async {
    final headers = <String, String>{'Content-Type': 'application/json'};
    if (geminiKey != null && geminiKey.trim().isNotEmpty) {
      headers['X-Gemini-Key'] = geminiKey.trim();
    }
    if (groqKey != null && groqKey.trim().isNotEmpty) {
      headers['X-Groq-Key'] = groqKey.trim();
    }
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/analyze-story',
          ),
          headers: headers,
          body: jsonEncode(<String, dynamic>{'filename': ?filename}),
        )
        .timeout(const Duration(seconds: 90));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to analyze story.'),
        statusCode: response.statusCode,
      );
    }
    return StoryAnalysisRecord.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<StoryAnalysisRecord?> getStoryAnalysis(String projectId) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/story-analysis',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode == 404) {
      return null;
    }
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load story analysis.'),
        statusCode: response.statusCode,
      );
    }
    return StoryAnalysisRecord.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<int> importCharactersFromAnalysis(String projectId) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/import-from-analysis',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to import characters.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    final added = decoded['added'];
    return added is List ? added.length : 0;
  }

  Future<List<Scene>> splitScene({
    required String projectId,
    required int sceneNumber,
    int? splitAtLine,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/split',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{'split_at_line': ?splitAtLine}),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to split scene.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as List<dynamic>;
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(Scene.fromJson)
        .toList();
  }

  Future<List<Scene>> mergeScenes({
    required String projectId,
    required int firstSceneNumber,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/merge',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, int>{
            'first_scene_number': firstSceneNumber,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to merge scenes.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as List<dynamic>;
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(Scene.fromJson)
        .toList();
  }

  Future<Scene> reviewScene({
    required String projectId,
    required int sceneNumber,
    required String status,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/review',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, String>{'status': status}),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to review scene.'),
        statusCode: response.statusCode,
      );
    }
    return Scene.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<Scene> regenerateScene({
    required String projectId,
    required int sceneNumber,
    String? geminiKey,
    String? groqKey,
  }) async {
    final headers = <String, String>{};
    if (geminiKey != null && geminiKey.trim().isNotEmpty) {
      headers['X-Gemini-Key'] = geminiKey.trim();
    }
    if (groqKey != null && groqKey.trim().isNotEmpty) {
      headers['X-Groq-Key'] = groqKey.trim();
    }
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/regenerate',
          ),
          headers: headers.isEmpty ? null : headers,
        )
        .timeout(const Duration(seconds: 60));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to regenerate scene.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    return Scene.fromJson(decoded['scene'] as Map<String, dynamic>);
  }

  Future<Shot> reviewShot({
    required String projectId,
    required int shotId,
    required String status,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/shots/$shotId/review',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, String>{'status': status}),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to review shot.'),
        statusCode: response.statusCode,
      );
    }
    return Shot.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  // =========================================================================
  // Milestone D API Methods — Assets, Providers, Modes, Estimates & Usage
  // =========================================================================

  String assetMediaUrl(String projectId, String filename, {int? version}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/assets/media/${Uri.encodeComponent(filename)}';
    return version == null ? base : '$base?v=$version';
  }

  Future<Map<String, dynamic>> getSystemProviders() async {
    final response = await _client
        .get(_endpoint('/system/providers'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load providers.'),
        statusCode: response.statusCode,
      );
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<StudioProject> updateProjectSettings({
    required String projectId,
    String? productionMode,
    String? aspectRatio,
    bool? offlineMode,
    double? budgetLimitUsd,
    bool includeBudgetLimit = false,
    double? budgetWarnUsd,
    bool includeBudgetWarn = false,
  }) async {
    final body = <String, dynamic>{
      'production_mode': ?productionMode,
      'aspect_ratio': ?aspectRatio,
      'offline_mode': ?offlineMode,
      if (includeBudgetLimit) 'budget_limit_usd': budgetLimitUsd,
      if (includeBudgetWarn) 'budget_warn_usd': budgetWarnUsd,
    };
    final response = await _client
        .patch(
          _endpoint('/projects/${Uri.encodeComponent(projectId)}/settings'),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(body),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update project settings.'),
        statusCode: response.statusCode,
      );
    }
    return StudioProject.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<RenderEstimate> estimateRender({
    required String projectId,
    int? sceneNumber,
    String provider = 'ffmpeg',
  }) async {
    final qp = <String, String>{
      'provider': provider,
      if (sceneNumber != null) 'scene_number': sceneNumber.toString(),
    };
    final uri = _endpoint(
      '/projects/${Uri.encodeComponent(projectId)}/render/estimate',
    ).replace(queryParameters: qp);
    final response =
        await _client.get(uri).timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to estimate render cost.'),
        statusCode: response.statusCode,
      );
    }
    return RenderEstimate.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<UsageSummary> getProjectUsage(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/usage'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load usage summary.'),
        statusCode: response.statusCode,
      );
    }
    return UsageSummary.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<List<ImageAsset>> listAssets({
    required String projectId,
    String? sourceType,
  }) async {
    final uri = _endpoint(
      '/projects/${Uri.encodeComponent(projectId)}/assets',
    ).replace(
      queryParameters: (sourceType != null && sourceType.isNotEmpty)
          ? <String, String>{'source_type': sourceType}
          : null,
    );
    final response =
        await _client.get(uri).timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load image assets.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /assets.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(ImageAsset.fromJson)
        .toList();
  }

  Future<ImageAsset> uploadAsset({
    required String projectId,
    required String filePath,
    String? label,
    int? characterId,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint('/projects/${Uri.encodeComponent(projectId)}/assets/upload'),
    );
    if (label != null && label.trim().isNotEmpty) {
      request.fields['label'] = label.trim();
    }
    if (characterId != null) {
      request.fields['character_id'] = characterId.toString();
    }
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to upload asset.'),
        statusCode: response.statusCode,
      );
    }
    return ImageAsset.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<Map<String, dynamic>> assignAsset({
    required String projectId,
    required int assetId,
    required String target,
    int? sceneNumber,
    int? shotId,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/assets/$assetId/assign',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'target': target,
            'scene_number': ?sceneNumber,
            'shot_id': ?shotId,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to assign asset.'),
        statusCode: response.statusCode,
      );
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<void> deleteAsset({
    required String projectId,
    required int assetId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/assets/$assetId',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete asset.'),
        statusCode: response.statusCode,
      );
    }
  }

  // =========================================================================
  // Milestone E API Methods — Audio Providers, Music Settings, SFX & Licenses
  // =========================================================================

  String musicMediaUrl(String projectId, String filename, {int? version}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/music/media/${Uri.encodeComponent(filename)}';
    return version == null ? base : '$base?v=$version';
  }

  String sfxMediaUrl(String projectId, String filename) =>
      '$baseUrl/projects/${Uri.encodeComponent(projectId)}/sfx/media/${Uri.encodeComponent(filename)}';

  String exportCreditsUrl(String projectId) =>
      '$baseUrl/projects/${Uri.encodeComponent(projectId)}/exports/credits.txt';

  Future<List<AudioProviderInfo>> listAudioProviders() async {
    final response = await _client
        .get(_endpoint('/system/audio-providers'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load audio providers.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    final raw = decoded['audio_providers'];
    return raw is List
        ? raw
            .whereType<Map<String, dynamic>>()
            .map(AudioProviderInfo.fromJson)
            .toList()
        : const <AudioProviderInfo>[];
  }

  Future<StudioProject> updateMusicSettings({
    required String projectId,
    required Map<String, dynamic> settings,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/music/settings',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(settings),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update music settings.'),
        statusCode: response.statusCode,
      );
    }
    return StudioProject.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<List<SfxEvent>> listSfxEvents({
    required String projectId,
    int? sceneNumber,
  }) async {
    final uri = _endpoint(
      '/projects/${Uri.encodeComponent(projectId)}/sfx',
    ).replace(
      queryParameters: sceneNumber != null
          ? <String, String>{'scene_number': sceneNumber.toString()}
          : null,
    );
    final response =
        await _client.get(uri).timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load SFX events.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /sfx.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(SfxEvent.fromJson)
        .toList();
  }

  Future<SfxEvent> uploadSfxEvent({
    required String projectId,
    required String filePath,
    required int sceneNumber,
    String category = 'custom',
    String? label,
    double startSeconds = 0.0,
    double volume = 0.6,
    double fadeInSec = 0.0,
    double fadeOutSec = 0.0,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint('/projects/${Uri.encodeComponent(projectId)}/sfx/upload'),
    );
    request.fields['scene_number'] = sceneNumber.toString();
    request.fields['category'] = category;
    request.fields['start_seconds'] = startSeconds.toString();
    request.fields['volume'] = volume.toString();
    request.fields['fade_in_sec'] = fadeInSec.toString();
    request.fields['fade_out_sec'] = fadeOutSec.toString();
    if (label != null && label.trim().isNotEmpty) {
      request.fields['label'] = label.trim();
    }
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to upload SFX.'),
        statusCode: response.statusCode,
      );
    }
    return SfxEvent.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<void> deleteSfxEvent({
    required String projectId,
    required int sfxId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/sfx/$sfxId',
          ),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete SFX.'),
        statusCode: response.statusCode,
      );
    }
  }

  Future<List<AudioLicenseRecord>> listAudioLicenses(String projectId) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/audio/licenses',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load audio licenses.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /audio/licenses.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(AudioLicenseRecord.fromJson)
        .toList();
  }

  Future<AudioLicenseRecord> addAudioLicense({
    required String projectId,
    required String mediaRole,
    String? originalFilename,
    String? filePath,
    String? source,
    String? creator,
    String licenseType = 'unknown',
    String? usageRestrictions,
    String? attributionText,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/audio/licenses',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'media_role': mediaRole,
            'original_filename': ?originalFilename,
            'file_path': ?filePath,
            'source': ?source,
            'creator': ?creator,
            'license_type': licenseType,
            'usage_restrictions': ?usageRestrictions,
            'attribution_text': ?attributionText,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to save audio license.'),
        statusCode: response.statusCode,
      );
    }
    return AudioLicenseRecord.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<void> deleteAudioLicense({
    required String projectId,
    required int licenseId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/audio/licenses/$licenseId',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete audio license.'),
        statusCode: response.statusCode,
      );
    }
  }

  // =========================================================================
  // Milestone F API Methods — Subtitles, Export Settings & Validation
  // =========================================================================

  String subtitleExportUrl(String projectId, String format) =>
      '$baseUrl/projects/${Uri.encodeComponent(projectId)}/subtitles/export?format=$format';

  Future<List<SubtitleCue>> listSubtitles(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/subtitles'))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load subtitles.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /subtitles.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(SubtitleCue.fromJson)
        .toList();
  }

  Future<List<SubtitleCue>> generateSubtitles({
    required String projectId,
    bool? includeSpeakerPrefix,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/subtitles/generate',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'include_speaker_prefix': ?includeSpeakerPrefix,
          }),
        )
        .timeout(const Duration(seconds: 30));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to generate subtitles.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    final raw = decoded['cues'];
    return raw is List
        ? raw
            .whereType<Map<String, dynamic>>()
            .map(SubtitleCue.fromJson)
            .toList()
        : const <SubtitleCue>[];
  }

  Future<SubtitleCue> updateSubtitleCue({
    required String projectId,
    required int cueId,
    required Map<String, dynamic> updates,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/subtitles/$cueId',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update subtitle cue.'),
        statusCode: response.statusCode,
      );
    }
    return SubtitleCue.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<void> deleteSubtitleCue({
    required String projectId,
    required int cueId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/subtitles/$cueId',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete subtitle cue.'),
        statusCode: response.statusCode,
      );
    }
  }

  Future<StudioProject> updateExportSettings({
    required String projectId,
    required Map<String, dynamic> settings,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/export/settings',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(settings),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update export settings.'),
        statusCode: response.statusCode,
      );
    }
    return StudioProject.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<ExportValidationResult> validateExport({
    required String projectId,
    bool thorough = false,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/export/validate',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{'thorough': thorough}),
        )
        .timeout(const Duration(seconds: 180));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to validate export.'),
        statusCode: response.statusCode,
      );
    }
    return ExportValidationResult.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  // =========================================================================
  // Milestone G API Helpers — Shot Reorder & Multi-Reference Character Images
  // =========================================================================

  Future<List<Shot>> reorderShots({
    required String projectId,
    required int sceneNumber,
    required List<int> shotIds,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/shots/reorder',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{'shot_ids': shotIds}),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to reorder shots.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /shots/reorder.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(Shot.fromJson)
        .toList();
  }

  Future<List<CharacterReferenceItem>> listCharacterReferences({
    required String projectId,
    required int characterId,
  }) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/references',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load character references.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /references.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(CharacterReferenceItem.fromJson)
        .toList();
  }

  Future<CharacterReferenceItem> addCharacterReference({
    required String projectId,
    required int characterId,
    required String filePath,
    String? label,
    String category = 'custom',
    String? description,
    bool isPrimary = false,
    int? outfitId,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint(
        '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/references',
      ),
    );
    if (label != null && label.trim().isNotEmpty) {
      request.fields['label'] = label.trim();
    }
    request.fields['category'] = category.trim().isEmpty ? 'custom' : category.trim();
    if (description != null && description.trim().isNotEmpty) {
      request.fields['description'] = description.trim();
    }
    request.fields['is_primary'] = isPrimary ? 'true' : 'false';
    if (outfitId != null) {
      request.fields['outfit_id'] = outfitId.toString();
    }
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to upload reference image.'),
        statusCode: response.statusCode,
      );
    }
    return CharacterReferenceItem.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<CharacterReferenceItem> updateCharacterReference({
    required String projectId,
    required int characterId,
    required int refId,
    required Map<String, dynamic> updates,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/references/$refId',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update reference image.'),
        statusCode: response.statusCode,
      );
    }
    return CharacterReferenceItem.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<CharacterReferenceItem> replaceCharacterReference({
    required String projectId,
    required int characterId,
    required int refId,
    required String filePath,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _endpoint(
        '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/references/$refId/replace',
      ),
    );
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final streamed =
        await _client.send(request).timeout(const Duration(seconds: 60));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to replace reference image.'),
        statusCode: response.statusCode,
      );
    }
    return CharacterReferenceItem.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<List<CharacterReferenceItem>> reorderCharacterReferences({
    required String projectId,
    required int characterId,
    required List<int> refIds,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/references/reorder',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{'ref_ids': refIds}),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to reorder reference images.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /references/reorder.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(CharacterReferenceItem.fromJson)
        .toList();
  }

  Future<void> deleteCharacterReference({
    required String projectId,
    required int characterId,
    required int refId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/references/$refId',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete reference image.'),
        statusCode: response.statusCode,
      );
    }
  }

  Future<List<CharacterOutfit>> listCharacterOutfits({
    required String projectId,
    required int characterId,
  }) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/outfits',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load character outfits.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /outfits.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(CharacterOutfit.fromJson)
        .toList();
  }

  Future<CharacterOutfit> addCharacterOutfit({
    required String projectId,
    required int characterId,
    required String name,
    String? description,
    bool isDefault = false,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/outfits',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'name': name.trim(),
            'description': (description != null && description.trim().isNotEmpty)
                ? description.trim()
                : null,
            'is_default': isDefault,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to create outfit.'),
        statusCode: response.statusCode,
      );
    }
    return CharacterOutfit.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<CharacterOutfit> updateCharacterOutfit({
    required String projectId,
    required int characterId,
    required int outfitId,
    required Map<String, dynamic> updates,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/outfits/$outfitId',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update outfit.'),
        statusCode: response.statusCode,
      );
    }
    return CharacterOutfit.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<void> deleteCharacterOutfit({
    required String projectId,
    required int characterId,
    required int outfitId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/characters/$characterId/outfits/$outfitId',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to delete outfit.'),
        statusCode: response.statusCode,
      );
    }
  }

  // =========================================================================
  // Milestone H API Methods — Unified Registry, Ping & Usage Export
  // =========================================================================

  String usageExportUrl(String projectId, String format) =>
      '$baseUrl/projects/${Uri.encodeComponent(projectId)}/usage/export?format=$format';

  Future<List<ProviderDescriptor>> listAllProviders() async {
    final response = await _client
        .get(_endpoint('/system/providers/all'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load provider registry.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    final raw = decoded['providers'];
    return raw is List
        ? raw
            .whereType<Map<String, dynamic>>()
            .map(ProviderDescriptor.fromJson)
            .toList()
        : const <ProviderDescriptor>[];
  }

  Future<ProviderPingResult> pingProvider({
    required String providerId,
    String? geminiKey,
    String? groqKey,
    String? elevenLabsKey,
    String? runwayKey,
    bool offlineMode = false,
  }) async {
    final headers = <String, String>{};
    if (geminiKey != null && geminiKey.trim().isNotEmpty) {
      headers['X-Gemini-Key'] = geminiKey.trim();
    }
    if (groqKey != null && groqKey.trim().isNotEmpty) {
      headers['X-Groq-Key'] = groqKey.trim();
    }
    if (elevenLabsKey != null && elevenLabsKey.trim().isNotEmpty) {
      headers['X-ElevenLabs-Key'] = elevenLabsKey.trim();
    }
    if (runwayKey != null && runwayKey.trim().isNotEmpty) {
      headers['X-Runway-Key'] = runwayKey.trim();
    }
    if (offlineMode) {
      headers['X-Offline-Mode'] = 'true';
    }
    final response = await _client
        .post(
          _endpoint(
            '/system/providers/${Uri.encodeComponent(providerId)}/ping',
          ),
          headers: headers.isEmpty ? null : headers,
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Provider ping failed.'),
        statusCode: response.statusCode,
      );
    }
    return ProviderPingResult.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  // =========================================================================
  // Stage 5 API Methods — Scene Character Memory & Dry-Run Video Prepare
  // =========================================================================

  Future<List<SceneCharacterAssignment>> listSceneCharacters({
    required String projectId,
    required int sceneId,
  }) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/characters',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load scene characters.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! List) {
      throw const ApiException('Unexpected response from /scenes/characters.');
    }
    return decoded
        .whereType<Map<String, dynamic>>()
        .map(SceneCharacterAssignment.fromJson)
        .toList();
  }

  Future<SceneCharacterAssignment> upsertSceneCharacter({
    required String projectId,
    required int sceneId,
    required int characterId,
    int? outfitId,
    String? consistencyOverride,
    String? appearanceOverride,
  }) async {
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/characters',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'character_id': characterId,
            'outfit_id': outfitId,
            'consistency_override': consistencyOverride,
            'appearance_override': appearanceOverride,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to assign character.'),
        statusCode: response.statusCode,
      );
    }
    return SceneCharacterAssignment.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<SceneCharacterAssignment> updateSceneCharacter({
    required String projectId,
    required int sceneId,
    required int assignmentId,
    required Map<String, dynamic> updates,
  }) async {
    final response = await _client
        .patch(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/characters/$assignmentId',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to update assignment.'),
        statusCode: response.statusCode,
      );
    }
    return SceneCharacterAssignment.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<void> deleteSceneCharacter({
    required String projectId,
    required int sceneId,
    required int assignmentId,
  }) async {
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/characters/$assignmentId',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to remove character assignment.'),
        statusCode: response.statusCode,
      );
    }
  }

  Future<List<CharacterSuggestion>> suggestSceneCharacters({
    required String projectId,
    required int sceneId,
  }) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/characters/suggest',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to suggest characters.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body);
    final raw = decoded is Map<String, dynamic> ? decoded['suggestions'] : null;
    if (raw is! List) {
      return const <CharacterSuggestion>[];
    }
    return raw
        .whereType<Map<String, dynamic>>()
        .map(CharacterSuggestion.fromJson)
        .toList();
  }

  Future<SceneReferenceBundle> getSceneReferenceBundle({
    required String projectId,
    required int sceneId,
  }) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/reference-bundle',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to load reference bundle.'),
        statusCode: response.statusCode,
      );
    }
    return SceneReferenceBundle.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<VideoPrepareResult> prepareSceneVideo({
    required String projectId,
    required int sceneId,
    String providerId = 'ffmpeg',
    String generationMode = 'image_to_video',
    double? durationSeconds,
    String negativePrompt = '',
    bool useCharacterMemory = true,
    String? model,
    String? promptOverride,
  }) async {
    final cleanModel = model?.trim();
    final cleanOverride = promptOverride?.trim();
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneId/video/prepare',
          ),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'provider_id': providerId,
            'generation_mode': generationMode,
            'duration_seconds': ?durationSeconds,
            'negative_prompt': negativePrompt,
            'use_character_memory': useCharacterMemory,
            if (cleanModel != null && cleanModel.isNotEmpty) 'model': cleanModel,
            if (cleanOverride != null && cleanOverride.isNotEmpty)
              'prompt_override': cleanOverride,
          }),
        )
        .timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to prepare video request.'),
        statusCode: response.statusCode,
      );
    }
    return VideoPrepareResult.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  String stagedClipFileUrl(String projectId, int sceneNumber, {String? filename}) {
    final base =
        '$baseUrl/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/staged-clip/file';
    final clean = filename?.trim();
    if (clean != null && clean.isNotEmpty) {
      return '$base?filename=${Uri.encodeQueryComponent(clean)}';
    }
    return base;
  }

  Future<StagedClipInfo> getStagedClip(String projectId, int sceneNumber) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/staged-clip',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to fetch staged clip info.'),
        statusCode: response.statusCode,
      );
    }
    return StagedClipInfo.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<List<StagedClipInfo>> listStagedClips(
    String projectId,
    int sceneNumber,
  ) async {
    final response = await _client
        .get(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/staged-clips',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to list staged clip attempts.'),
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(response.body) as Map<String, dynamic>;
    final raw = decoded['attempts'];
    if (raw is! List) return const <StagedClipInfo>[];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(StagedClipInfo.fromJson)
        .toList();
  }

  Future<Map<String, dynamic>> acceptStagedClip(
    String projectId,
    int sceneNumber, {
    String? filename,
  }) async {
    final clean = filename?.trim();
    final qp = (clean != null && clean.isNotEmpty)
        ? '?filename=${Uri.encodeQueryComponent(clean)}'
        : '';
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/staged-clip/accept$qp',
          ),
        )
        .timeout(const Duration(seconds: 20));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to accept staged clip.'),
        statusCode: response.statusCode,
      );
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> rejectStagedClip(
    String projectId,
    int sceneNumber, {
    String? filename,
  }) async {
    final clean = filename?.trim();
    final qp = (clean != null && clean.isNotEmpty)
        ? '?filename=${Uri.encodeQueryComponent(clean)}'
        : '';
    final response = await _client
        .delete(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/scenes/$sceneNumber/staged-clip$qp',
          ),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to reject staged clip.'),
        statusCode: response.statusCode,
      );
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> cancelRunwayTask(
    String projectId,
    String taskId, {
    String? runwayKey,
  }) async {
    final headers = <String, String>{};
    final key = runwayKey?.trim();
    if (key != null && key.isNotEmpty) {
      headers['X-Runway-Key'] = key;
    }
    final response = await _client
        .post(
          _endpoint(
            '/projects/${Uri.encodeComponent(projectId)}/videos/runway/cancel/${Uri.encodeComponent(taskId)}',
          ),
          headers: headers,
        )
        .timeout(const Duration(seconds: 20));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to cancel remote Runway task.'),
        statusCode: response.statusCode,
      );
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<ProjectCacheInfo> getProjectCache(String projectId) async {
    final response = await _client
        .get(_endpoint('/projects/${Uri.encodeComponent(projectId)}/cache'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to read cache info.'),
        statusCode: response.statusCode,
      );
    }
    return ProjectCacheInfo.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }

  Future<CacheClearResult> clearProjectCache(
    String projectId, {
    bool clearThumbs = true,
    bool clearExportCache = true,
  }) async {
    final response = await _client
        .post(
          _endpoint('/projects/${Uri.encodeComponent(projectId)}/cache/clear'),
          headers: const <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'clear_thumbs': clearThumbs,
            'clear_export_cache': clearExportCache,
          }),
        )
        .timeout(const Duration(seconds: 20));
    if (response.statusCode != 200) {
      throw ApiException(
        _extractErrorDetail(response, 'Failed to clear cache.'),
        statusCode: response.statusCode,
      );
    }
    return CacheClearResult.fromJson(
      jsonDecode(response.body) as Map<String, dynamic>,
    );
  }
}
