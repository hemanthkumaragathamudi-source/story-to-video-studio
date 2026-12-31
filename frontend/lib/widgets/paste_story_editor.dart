import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';

/// Sanitizes an entered filename for Windows/backend upload and ensures `.txt` or `.md`.
String normalizeStoryFilename(String raw) {
  var cleaned = raw.trim();
  if (cleaned.isEmpty) {
    return 'story.txt';
  }
  cleaned = cleaned.replaceAll(RegExp(r'[<>:"/\\|?*\x00-\x1F]'), '_');
  cleaned = cleaned.replaceAll(RegExp(r'^[.\s]+|[.\s]+$'), '');
  if (cleaned.isEmpty) {
    return 'story.txt';
  }
  final lower = cleaned.toLowerCase();
  if (!lower.endsWith('.txt') && !lower.endsWith('.md')) {
    cleaned = '$cleaned.txt';
  }
  final stemEnd = cleaned.lastIndexOf('.');
  final stem = stemEnd > 0 ? cleaned.substring(0, stemEnd).trim() : '';
  if (stem.isEmpty || stem == '_' * stem.length && !RegExp(r'[A-Za-z0-9]').hasMatch(stem)) {
    // Allow underscore-only stems only if user didn't submit pure stripped symbols
    if (stem.isEmpty) {
      return 'story.txt';
    }
  }
  return cleaned;
}

class PasteStoryEditor extends StatefulWidget {
  const PasteStoryEditor({
    super.key,
    required this.api,
    required this.projectId,
    required this.filenameController,
    required this.textController,
    required this.isUploading,
    required this.onUploadStarted,
    required this.onUploadSuccess,
    required this.onUploadError,
    required this.bgColor,
    required this.surfaceColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
  });

  final StudioApiClient api;
  final String projectId;
  final TextEditingController filenameController;
  final TextEditingController textController;
  final bool isUploading;
  final VoidCallback onUploadStarted;
  final ValueChanged<UploadResult> onUploadSuccess;
  final ValueChanged<String> onUploadError;
  final Color bgColor;
  final Color surfaceColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;

  @override
  State<PasteStoryEditor> createState() => _PasteStoryEditorState();
}

class _PasteStoryEditorState extends State<PasteStoryEditor> {
  String? _validationError;

  @override
  void initState() {
    super.initState();
    widget.textController.addListener(_onTextChanged);
  }

  @override
  void didUpdateWidget(covariant PasteStoryEditor oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.textController != widget.textController) {
      oldWidget.textController.removeListener(_onTextChanged);
      widget.textController.addListener(_onTextChanged);
    }
  }

  @override
  void dispose() {
    widget.textController.removeListener(_onTextChanged);
    super.dispose();
  }

  void _onTextChanged() {
    if (!mounted) {
      return;
    }
    if (_validationError != null && widget.textController.text.trim().isNotEmpty) {
      setState(() => _validationError = null);
    } else {
      setState(() {});
    }
  }

  Future<void> _saveStory() async {
    if (widget.isUploading) {
      return;
    }
    final rawText = widget.textController.text;
    if (rawText.trim().isEmpty) {
      setState(() => _validationError = 'Paste or write story text before saving.');
      return;
    }

    final safeName = normalizeStoryFilename(widget.filenameController.text);
    if (widget.filenameController.text != safeName) {
      widget.filenameController.text = safeName;
    }

    setState(() => _validationError = null);
    widget.onUploadStarted();

    final bytes = Uint8List.fromList(utf8.encode(rawText));
    try {
      final result = await widget.api.uploadFile(
        projectId: widget.projectId,
        filename: safeName,
        filePath: null,
        readBytes: () async => bytes,
      );
      if (!mounted) {
        return;
      }
      widget.onUploadSuccess(result);
    } on ApiException catch (e) {
      if (!mounted) {
        return;
      }
      widget.onUploadError(e.message);
    } catch (e) {
      if (!mounted) {
        return;
      }
      widget.onUploadError('Unexpected upload error: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final charCount = widget.textController.text.length;
    final hasText = widget.textController.text.isNotEmpty;

    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: widget.bgColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          TextField(
            controller: widget.filenameController,
            enabled: !widget.isUploading,
            style: TextStyle(
              fontSize: 12,
              fontFamily: 'monospace',
              color: widget.inkColor,
            ),
            decoration: const InputDecoration(
              labelText: 'Filename (.txt or .md)',
              hintText: 'story.txt',
              isDense: true,
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: widget.textController,
            enabled: !widget.isUploading,
            minLines: 6,
            maxLines: 12,
            keyboardType: TextInputType.multiline,
            style: TextStyle(fontSize: 13, color: widget.inkColor, height: 1.4),
            decoration: const InputDecoration(
              hintText: 'Paste or write your story here...',
              alignLabelWithHint: true,
            ),
          ),
          if (_validationError != null) ...<Widget>[
            const SizedBox(height: 6),
            Text(
              _validationError!,
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: widget.inkColor,
              ),
            ),
          ],
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(
                '$charCount chars',
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: widget.mutedColor,
                ),
              ),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: <Widget>[
                  OutlinedButton(
                    onPressed: (widget.isUploading || !hasText)
                        ? null
                        : () {
                            widget.textController.clear();
                            setState(() => _validationError = null);
                          },
                    child: const Text('Clear'),
                  ),
                  FilledButton(
                    onPressed: widget.isUploading ? null : _saveStory,
                    child: Text(
                      widget.isUploading ? 'Saving...' : 'Save as Story',
                    ),
                  ),
                ],
              ),
            ],
          ),
        ],
      ),
    );
  }
}
