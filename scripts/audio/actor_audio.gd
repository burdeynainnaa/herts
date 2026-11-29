extends RefCounted


static func create_player(parent: Node3D, node_name: String, stream: AudioStream) -> AudioStreamPlayer3D:
	var player := AudioStreamPlayer3D.new()
	player.name = node_name
	player.stream = stream
	player.position = Vector3.UP * 0.6
	player.volume_db = -8.0
	player.unit_size = 6.0
	player.max_distance = 24.0
	player.max_polyphony = 6
	parent.add_child(player)
	return player


static func crossed_phase(previous: float, current: float, marker: float) -> bool:
	var traveled := fposmod(current - previous, 1.0)
	var distance := fposmod(marker - previous, 1.0)
	return traveled > 0.0 and distance > 0.0 and distance <= traveled
