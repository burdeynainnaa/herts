extends Node3D

const GROUND_CLEARANCE := 0.42


func _enter_tree() -> void:
	visible = false


func _ready() -> void:
	await get_tree().physics_frame
	var terrain := get_node_or_null("../WalkableTerrain") as CollisionObject3D
	for child in get_children():
		if not child is GPUParticles3D or not child.name.begins_with("GroundMist"):
			continue
		var mist := child as GPUParticles3D
		if terrain != null:
			_align_to_terrain(mist, terrain)
	visible = true


func _align_to_terrain(mist: GPUParticles3D, terrain: CollisionObject3D) -> void:
	var origin := mist.global_position
	var query := PhysicsRayQueryParameters3D.create(
		origin + Vector3.UP * 30.0,
		origin + Vector3.DOWN * 30.0,
		terrain.collision_layer
	)
	var excluded: Array[RID] = []
	for attempt in range(16):
		query.exclude = excluded
		var hit := get_world_3d().direct_space_state.intersect_ray(query)
		if hit.is_empty():
			return
		if hit.collider == terrain:
			mist.global_position.y = hit.position.y + GROUND_CLEARANCE
			return
		excluded.append(hit.rid)
