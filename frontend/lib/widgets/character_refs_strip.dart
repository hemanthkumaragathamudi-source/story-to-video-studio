import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class CharacterRefsStrip extends StatefulWidget {
  const CharacterRefsStrip({
    super.key,
    required this.api,
    required this.projectId,
    required this.characterId,
    required this.borderColor,
    required this.subtleColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
  });

  final StudioApiClient api;
  final String projectId;
  final int characterId;
  final Color borderColor;
  final Color subtleColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;

  @override
  State<CharacterRefsStrip> createState() => _CharacterRefsStripState();
}

class _CharacterRefsStripState extends State<CharacterRefsStrip> {
  List<CharacterReferenceItem> _refs = <CharacterReferenceItem>[];
  bool _loading = true;
  bool _uploading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final list = await widget.api.listCharacterReferences(
        projectId: widget.projectId,
        characterId: widget.characterId,
      );
      if (mounted) {
        setState(() {
          _refs = list;
          _loading = false;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = 'Unable to load reference images: $e';
        });
      }
    }
  }

  Future<void> _upload() async {
    final picked = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: const <String>['png', 'jpg', 'jpeg'],
    );
    final path = picked?.path;
    if (path == null || path.isEmpty) {
      return;
    }
    setState(() {
      _uploading = true;
      _error = null;
    });
    try {
      await widget.api.addCharacterReference(
        projectId: widget.projectId,
        characterId: widget.characterId,
        filePath: path,
      );
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Upload failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _uploading = false);
      }
    }
  }

  Future<void> _delete(CharacterReferenceItem item) async {
    final ok = await showConfirmDialog(
      context,
      title: 'Delete Reference Image',
      message: 'Remove "${item.label ?? item.imagePath}"?',
    );
    if (!ok || !mounted) {
      return;
    }
    try {
      await widget.api.deleteCharacterReference(
        projectId: widget.projectId,
        characterId: widget.characterId,
        refId: item.id,
      );
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Delete failed: $e');
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Row(
          children: <Widget>[
            Text(
              'REFERENCE GALLERY (${_refs.length})',
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.w700,
                letterSpacing: 0.9,
                color: widget.secondaryColor,
              ),
            ),
            const Spacer(),
            TextButton.icon(
              onPressed: _uploading ? null : _upload,
              icon: const Icon(Icons.add_photo_alternate_outlined, size: 14),
              label: Text(_uploading ? 'Uploading...' : 'Add Reference'),
            ),
          ],
        ),
        if (_loading)
          const LinearProgressIndicator(minHeight: 2)
        else if (_error != null)
          Text(
            _error!,
            style: TextStyle(fontSize: 11, color: widget.inkColor),
          )
        else if (_refs.isEmpty)
          Text(
            'No additional reference angles yet.',
            style: TextStyle(fontSize: 11, color: widget.mutedColor),
          )
        else
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: <Widget>[
              for (final ref in _refs)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: widget.subtleColor,
                    border: Border.all(color: widget.borderColor),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      Icon(
                        Icons.image_outlined,
                        size: 13,
                        color: widget.secondaryColor,
                      ),
                      const SizedBox(width: 4),
                      Text(
                        ref.label ?? ref.imagePath.split(RegExp(r'[/\\]')).last,
                        style: TextStyle(fontSize: 10, color: widget.inkColor),
                      ),
                      const SizedBox(width: 2),
                      InkWell(
                        onTap: () => _delete(ref),
                        child: Icon(
                          Icons.close,
                          size: 13,
                          color: widget.secondaryColor,
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
      ],
    );
  }
}
