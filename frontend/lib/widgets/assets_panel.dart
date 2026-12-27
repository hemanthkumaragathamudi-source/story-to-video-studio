import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class AssetsPanel extends StatefulWidget {
  const AssetsPanel({
    super.key,
    required this.api,
    required this.projectId,
    required this.scenes,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onAssigned,
  });

  final StudioApiClient api;
  final String projectId;
  final List<Scene> scenes;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final VoidCallback onAssigned;

  @override
  State<AssetsPanel> createState() => _AssetsPanelState();
}

class _AssetsPanelState extends State<AssetsPanel> {
  bool _expanded = false;
  bool _loading = false;
  bool _uploading = false;
  String? _error;
  String? _statusMessage;
  String _filter = 'all';
  List<ImageAsset> _assets = <ImageAsset>[];

  @override
  void didUpdateWidget(covariant AssetsPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.projectId != widget.projectId) {
      _assets = <ImageAsset>[];
      _error = null;
      _statusMessage = null;
      if (_expanded) {
        _load();
      }
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.api.listAssets(
        projectId: widget.projectId,
        sourceType: _filter == 'all' ? null : _filter,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _assets = list;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  Future<void> _uploadAsset() async {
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
      _statusMessage = null;
    });
    try {
      final asset = await widget.api.uploadAsset(
        projectId: widget.projectId,
        filePath: path,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _statusMessage = 'Uploaded ${asset.originalFilename}.';
      });
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _uploading = false);
      }
    }
  }

  Future<void> _assignToScene(ImageAsset asset) async {
    if (widget.scenes.isEmpty) {
      setState(() => _error = 'Create a scene before assigning an asset.');
      return;
    }
    int selectedScene = widget.scenes.first.sceneNumber;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: Text('Assign ${asset.sourceBadge} Asset'),
          content: DropdownButtonFormField<int>(
            initialValue: selectedScene,
            decoration: const InputDecoration(labelText: 'Target scene'),
            items: widget.scenes
                .map(
                  (s) => DropdownMenuItem<int>(
                    value: s.sceneNumber,
                    child: Text('Scene ${s.sceneNumber}: ${s.title}'),
                  ),
                )
                .toList(),
            onChanged: (v) {
              if (v != null) {
                setDialog(() => selectedScene = v);
              }
            },
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Assign'),
            ),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) {
      return;
    }
    try {
      await widget.api.assignAsset(
        projectId: widget.projectId,
        assetId: asset.id,
        target: 'scene',
        sceneNumber: selectedScene,
      );
      if (mounted) {
        setState(() {
          _statusMessage =
              'Assigned ${asset.originalFilename} to Scene $selectedScene.';
          _error = null;
        });
      }
      widget.onAssigned();
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    }
  }

  Future<void> _deleteAsset(ImageAsset asset) async {
    final confirmed = await showConfirmDialog(
      context,
      title: 'Delete Image Asset',
      message: 'Remove "${asset.label ?? asset.originalFilename}" from the asset library?',
    );
    if (!confirmed || !mounted) {
      return;
    }
    try {
      await widget.api.deleteAsset(
        projectId: widget.projectId,
        assetId: asset.id,
      );
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          InkWell(
            onTap: () {
              setState(() => _expanded = !_expanded);
              if (_expanded && _assets.isEmpty && !_loading) {
                _load();
              }
            },
            child: Row(
              children: <Widget>[
                Icon(
                  _expanded ? Icons.expand_less : Icons.expand_more,
                  size: 18,
                  color: widget.secondaryColor,
                ),
                const SizedBox(width: 6),
                Text(
                  'IMAGE ASSET LIBRARY${_assets.isNotEmpty ? ' (${_assets.length})' : ''}',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.1,
                    color: widget.secondaryColor,
                  ),
                ),
                const Spacer(),
                OutlinedButton.icon(
                  onPressed: _uploading ? null : _uploadAsset,
                  icon: const Icon(Icons.upload_file, size: 14),
                  label: Text(_uploading ? 'Uploading...' : 'Upload Image'),
                ),
              ],
            ),
          ),
          if (_expanded) ...<Widget>[
            const SizedBox(height: 10),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: <Widget>[
                for (final f in const <String>[
                  'all',
                  'imported',
                  'panel',
                  'mock_placeholder',
                ])
                  ChoiceChip(
                    label: Text(
                      f == 'mock_placeholder'
                          ? 'MOCK'
                          : f.toUpperCase(),
                      style: const TextStyle(fontSize: 10),
                    ),
                    selected: _filter == f,
                    onSelected: (_) {
                      setState(() => _filter = f);
                      _load();
                    },
                    selectedColor: widget.inkColor,
                    labelStyle: TextStyle(
                      color:
                          _filter == f ? widget.surfaceColor : widget.inkColor,
                    ),
                    backgroundColor: widget.subtleColor,
                    side: BorderSide(color: widget.borderColor),
                    visualDensity: VisualDensity.compact,
                  ),
                IconButton(
                  tooltip: 'Refresh assets',
                  onPressed: _loading ? null : _load,
                  icon: const Icon(Icons.refresh, size: 16),
                  color: widget.secondaryColor,
                  visualDensity: VisualDensity.compact,
                ),
              ],
            ),
            if (_loading)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 8),
                child: LinearProgressIndicator(minHeight: 2),
              ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _error!,
                  style: TextStyle(fontSize: 11, color: widget.inkColor),
                ),
              ),
            if (_statusMessage != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _statusMessage!,
                  style: TextStyle(fontSize: 11, color: widget.secondaryColor),
                ),
              ),
            if (!_loading && _assets.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  'No archived image assets yet. Uploads, panels, and mock cards are archived here for reuse.',
                  style: TextStyle(fontSize: 11, color: widget.mutedColor),
                ),
              ),
            if (_assets.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  for (final asset in _assets)
                    Container(
                      width: 220,
                      padding: const EdgeInsets.all(8),
                      decoration: BoxDecoration(
                        color: widget.subtleColor,
                        border: Border.all(color: widget.borderColor),
                        borderRadius: BorderRadius.circular(4),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          ClipRRect(
                            borderRadius: BorderRadius.circular(3),
                            child: SizedBox(
                              height: 96,
                              width: double.infinity,
                              child: asset.filename.toLowerCase().endsWith('.svg')
                                  ? SvgPicture.network(
                                      widget.api.assetMediaUrl(
                                        widget.projectId,
                                        asset.filename,
                                      ),
                                      fit: BoxFit.cover,
                                    )
                                  : Image.network(
                                      widget.api.assetMediaUrl(
                                        widget.projectId,
                                        asset.filename,
                                      ),
                                      fit: BoxFit.cover,
                                      errorBuilder: (_, _, _) => Center(
                                        child: Icon(
                                          Icons.broken_image_outlined,
                                          color: widget.mutedColor,
                                        ),
                                      ),
                                    ),
                            ),
                          ),
                          const SizedBox(height: 6),
                          Row(
                            children: <Widget>[
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 5,
                                  vertical: 2,
                                ),
                                decoration: BoxDecoration(
                                  border: Border.all(color: widget.inkColor),
                                  borderRadius: BorderRadius.circular(2),
                                ),
                                child: Text(
                                  asset.sourceBadge,
                                  style: TextStyle(
                                    fontSize: 9,
                                    fontWeight: FontWeight.w700,
                                    fontFamily: 'monospace',
                                    color: widget.inkColor,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 6),
                              Expanded(
                                child: Text(
                                  asset.label ?? asset.originalFilename,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w600,
                                    color: widget.inkColor,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '${asset.dimensionsLabel.isNotEmpty ? '${asset.dimensionsLabel} · ' : ''}${formatBytes(asset.sizeBytes)}',
                            style: TextStyle(
                              fontSize: 10,
                              fontFamily: 'monospace',
                              color: widget.mutedColor,
                            ),
                          ),
                          const SizedBox(height: 6),
                          Row(
                            children: <Widget>[
                              Expanded(
                                child: OutlinedButton(
                                  onPressed: () => _assignToScene(asset),
                                  child: const Text(
                                    'Assign',
                                    style: TextStyle(fontSize: 11),
                                  ),
                                ),
                              ),
                              const SizedBox(width: 4),
                              IconButton(
                                tooltip: 'Delete asset',
                                onPressed: () => _deleteAsset(asset),
                                icon: const Icon(
                                  Icons.delete_outline,
                                  size: 16,
                                ),
                                color: widget.secondaryColor,
                                visualDensity: VisualDensity.compact,
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ],
          ],
        ],
      ),
    );
  }
}
