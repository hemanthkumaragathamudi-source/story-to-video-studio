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
          errorMessage: 'HTTP ${response.statusCode}: ${response.reasonPhrase ?? 'Unexpected response'}',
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
        String detail = response.body.trim();
        try {
          final parsed = jsonDecode(response.body);
          if (parsed is Map<String, dynamic> && parsed['detail'] != null) {
            detail = parsed['detail'].toString();
          }
        } catch (_) {
          // Keep raw response body if it is not JSON.
        }
        throw ApiException(
          detail.isEmpty
              ? 'Upload failed with HTTP ${response.statusCode}.'
              : 'HTTP ${response.statusCode}: $detail',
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

  void dispose() {
    _client.close();
  }
}
