import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import 'models.dart';

class ApiException implements Exception {
  const ApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  @override
  String toString() => message;
}

class StudioApiClient {
  StudioApiClient({
    this.baseUrl = 'http://127.0.0.1:8000',
    http.Client? client,
  }) : _client = client ?? http.Client();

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

  Future<SplitResult> splitStoryIntoScenes({
    required String projectId,
    String? filename,
    String? geminiKey,
    String? groqKey,
  }) async {
    final trimmedFilename = filename?.trim();
    final body = (trimmedFilename != null && trimmedFilename.isNotEmpty)
        ? <String, dynamic>{'filename': trimmedFilename}
        : <String, dynamic>{};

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
    String? referenceImagePath,
    String? bodyType,
    String? height,
    String? hair,
    String? outfit,
    String? artStyle,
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
              'reference_image_path': cleanOpt(referenceImagePath),
              'body_type': cleanOpt(bodyType),
              'height': cleanOpt(height),
              'hair': cleanOpt(hair),
              'outfit': cleanOpt(outfit),
              'art_style': cleanOpt(artStyle),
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
  }) async {
    final trimmedText = text?.trim();
    final body = <String, dynamic>{
      'voice_preset': voicePreset,
      'text': (trimmedText == null || trimmedText.isEmpty) ? null : trimmedText,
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
  }) async {
    final headers = <String, String>{};
    final cleanKey = runwayKey?.trim();
    if (cleanKey != null && cleanKey.isNotEmpty) {
      headers['X-Runway-Key'] = cleanKey;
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
}
