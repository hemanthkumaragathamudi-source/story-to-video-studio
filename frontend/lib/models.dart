import 'package:flutter/foundation.dart';

const String kFixedAnimeStyleTag = 'Anime';

const List<String> kAllowedUploadExtensions = <String>[
  'txt',
  'md',
  'png',
  'jpg',
  'jpeg',
  'pdf',
];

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

class StudioProject {
  StudioProject({
    required this.id,
    required this.title,
    required this.createdAt,
    this.styleTag = kFixedAnimeStyleTag,
    List<UploadResult>? uploads,
  }) : uploads = uploads ?? <UploadResult>[];

  final String id;
  final String title;
  final String styleTag;
  final DateTime createdAt;
  final List<UploadResult> uploads;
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
