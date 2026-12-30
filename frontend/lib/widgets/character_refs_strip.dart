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
    this.outfits = const <CharacterOutfit>[],
  });

  final StudioApiClient api;
  final String projectId;
  final int characterId;
  final Color borderColor;
  final Color subtleColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final List<CharacterOutfit> outfits;

  @override
  State<CharacterRefsStrip> createState() => _CharacterRefsStripState();
}

class _CharacterRefsStripState extends State<CharacterRefsStrip> {
  List<CharacterReferenceItem> _refs = <CharacterReferenceItem>[];
  bool _loading = true;
  bool _uploading = false;
  bool _busy = false;
  int _imgVersion = 0;
  String _selectedCategory = 'custom';
  int? _selectedOutfitId;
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
        category: _selectedCategory,
        isPrimary: _refs.isEmpty,
        outfitId: widget.outfits.any((o) => o.id == _selectedOutfitId)
            ? _selectedOutfitId
            : null,
      );
      _imgVersion++;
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

  Future<void> _setPrimary(CharacterReferenceItem item) async {
    if (_busy || item.isPrimary) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.updateCharacterReference(
        projectId: widget.projectId,
        characterId: widget.characterId,
        refId: item.id,
        updates: const <String, dynamic>{'is_primary': true},
      );
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Failed setting primary reference: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _replace(CharacterReferenceItem item) async {
    if (_busy) {
      return;
    }
    final picked = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: const <String>['png', 'jpg', 'jpeg'],
    );
    final path = picked?.path;
    if (path == null || path.isEmpty) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.replaceCharacterReference(
        projectId: widget.projectId,
        characterId: widget.characterId,
        refId: item.id,
        filePath: path,
      );
      _imgVersion++;
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Replace failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _move(int index, int delta) async {
    final target = index + delta;
    if (_busy || target < 0 || target >= _refs.length) {
      return;
    }
    final ids = _refs.map((r) => r.id).toList();
    final moved = ids.removeAt(index);
    ids.insert(target, moved);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final reordered = await widget.api.reorderCharacterReferences(
        projectId: widget.projectId,
        characterId: widget.characterId,
        refIds: ids,
      );
      if (mounted) {
        setState(() => _refs = reordered);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Reorder failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _delete(CharacterReferenceItem item) async {
    final ok = await showConfirmDialog(
      context,
      title: 'Delete Reference Image',
      message: 'Remove "${item.label ?? item.filename}"?',
    );
    if (!ok || !mounted) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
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
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Wrap(
          spacing: 8,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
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
            SizedBox(
              width: 120,
              child: DropdownButtonFormField<String>(
                initialValue: _selectedCategory,
                isExpanded: true,
                isDense: true,
                decoration: const InputDecoration(
                  contentPadding: EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 6,
                  ),
                ),
                items: kReferenceCategories
                    .map(
                      (c) => DropdownMenuItem<String>(
                        value: c,
                        child: Text(
                          c.replaceAll('_', ' '),
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 10),
                        ),
                      ),
                    )
                    .toList(),
                onChanged: _uploading
                    ? null
                    : (v) {
                        if (v != null) {
                          setState(() => _selectedCategory = v);
                        }
                      },
              ),
            ),
            if (widget.outfits.isNotEmpty)
              SizedBox(
                width: 130,
                child: DropdownButtonFormField<int?>(
                  key: ValueKey<String>(
                    'ref-outfit-${widget.outfits.length}-${_selectedOutfitId ?? 'none'}',
                  ),
                  initialValue:
                      widget.outfits.any((o) => o.id == _selectedOutfitId)
                          ? _selectedOutfitId
                          : null,
                  isExpanded: true,
                  isDense: true,
                  decoration: const InputDecoration(
                    contentPadding: EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 6,
                    ),
                  ),
                  items: <DropdownMenuItem<int?>>[
                    const DropdownMenuItem<int?>(
                      value: null,
                      child: Text(
                        'General ref',
                        style: TextStyle(fontSize: 10),
                      ),
                    ),
                    for (final o in widget.outfits)
                      DropdownMenuItem<int?>(
                        value: o.id,
                        child: Text(
                          o.name,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 10),
                        ),
                      ),
                  ],
                  onChanged: _uploading
                      ? null
                      : (v) => setState(() => _selectedOutfitId = v),
                ),
              ),
            TextButton.icon(
              onPressed: _uploading || _busy ? null : _upload,
              icon: const Icon(Icons.add_photo_alternate_outlined, size: 14),
              label: Text(_uploading ? 'Uploading...' : 'Add Reference'),
            ),
          ],
        ),
        const SizedBox(height: 6),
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
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              for (int i = 0; i < _refs.length; i++)
                _buildRefCard(_refs[i], i),
            ],
          ),
      ],
    );
  }

  Widget _buildRefCard(CharacterReferenceItem ref, int index) {
    final thumbUrl = widget.api.characterReferenceThumbUrl(
      widget.projectId,
      ref.filename,
      version: _imgVersion,
    );
    final dimText = (ref.width != null && ref.height != null)
        ? '${ref.width}x${ref.height}'
        : null;
    final outfitName = ref.outfitId == null
        ? null
        : widget.outfits
            .where((o) => o.id == ref.outfitId)
            .map((o) => o.name)
            .firstOrNull;

    return Container(
      width: 146,
      decoration: BoxDecoration(
        color: widget.subtleColor,
        border: Border.all(
          color: ref.isPrimary ? widget.inkColor : widget.borderColor,
          width: ref.isPrimary ? 1.4 : 1.0,
        ),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          SizedBox(
            height: 82,
            child: ClipRRect(
              borderRadius: const BorderRadius.vertical(
                top: Radius.circular(3),
              ),
              child: Image.network(
                thumbUrl,
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => Center(
                  child: Icon(
                    Icons.image_outlined,
                    size: 22,
                    color: widget.mutedColor,
                  ),
                ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(6, 4, 6, 4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 1,
                      ),
                      decoration: BoxDecoration(
                        border: Border.all(color: widget.borderColor),
                        borderRadius: BorderRadius.circular(2),
                      ),
                      child: Text(
                        ref.category.toUpperCase().replaceAll('_', ' '),
                        style: TextStyle(
                          fontSize: 8,
                          fontWeight: FontWeight.w700,
                          color: widget.secondaryColor,
                        ),
                      ),
                    ),
                    const Spacer(),
                    if (ref.isPrimary)
                      Icon(
                        Icons.star_rounded,
                        size: 13,
                        color: widget.inkColor,
                      ),
                  ],
                ),
                const SizedBox(height: 2),
                Text(
                  ref.label ?? ref.filename,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 10, color: widget.inkColor),
                ),
                if (dimText != null)
                  Text(
                    dimText,
                    style: TextStyle(
                      fontSize: 9,
                      fontFamily: 'monospace',
                      color: widget.mutedColor,
                    ),
                  ),
                if (outfitName != null)
                  Text(
                    'Outfit: $outfitName',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 9,
                      color: widget.secondaryColor,
                    ),
                  ),
                const SizedBox(height: 2),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: <Widget>[
                    _iconBtn(
                      tooltip: 'Move up',
                      icon: Icons.arrow_upward,
                      onPressed: _busy || index == 0
                          ? null
                          : () => _move(index, -1),
                    ),
                    _iconBtn(
                      tooltip: 'Move down',
                      icon: Icons.arrow_downward,
                      onPressed: _busy || index == _refs.length - 1
                          ? null
                          : () => _move(index, 1),
                    ),
                    _iconBtn(
                      tooltip: ref.isPrimary ? 'Primary' : 'Set primary',
                      icon: ref.isPrimary
                          ? Icons.star_rounded
                          : Icons.star_outline_rounded,
                      onPressed: _busy || ref.isPrimary
                          ? null
                          : () => _setPrimary(ref),
                    ),
                    _iconBtn(
                      tooltip: 'Replace image',
                      icon: Icons.swap_horiz,
                      onPressed: _busy ? null : () => _replace(ref),
                    ),
                    _iconBtn(
                      tooltip: 'Delete reference',
                      icon: Icons.close,
                      onPressed: _busy ? null : () => _delete(ref),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _iconBtn({
    required String tooltip,
    required IconData icon,
    required VoidCallback? onPressed,
  }) {
    return SizedBox(
      width: 24,
      height: 22,
      child: IconButton(
        tooltip: tooltip,
        padding: EdgeInsets.zero,
        constraints: const BoxConstraints(),
        onPressed: onPressed,
        icon: Icon(
          icon,
          size: 13,
          color: onPressed == null ? widget.mutedColor : widget.inkColor,
        ),
      ),
    );
  }
}
