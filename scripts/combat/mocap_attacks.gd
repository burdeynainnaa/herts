class_name MocapAttacks
extends RefCounted
## The player's motion-captured blows: sabre cuts for the LMB combo and a front
## kick on F. Each press of the combo draws its clip at random (never the one
## just played): the opening cuts from LIGHT, the third blow from FINISHERS.
## The clips are Mixamo captures retargeted onto the Herts Cossack skeleton by
## tools/extract_fbx_anims.py (in place: the controller carries the body forward
## during each lunge instead of the clip).
##
## SLASH    a short diagonal cut stepping in, the combo opener.
## OUTWARD  a braced outward backhand slash.
## SPIN     a full turn with the blade held high, cutting all around; the
##          capture turns the body itself, so no extra spin is added.
## WHIRL    a fast stepping whirl that ends in a cut, cutting all around.
## LEAP     a leaping double spin that comes down with a chop.
## KICK     a front kick: little damage, shoves the target back and staggers it.

const SLASH := &"MocapSlash"
const OUTWARD := &"MocapOutwardSlash"
const SPIN := &"MocapHighSpin"
const WHIRL := &"MocapWhirl"
const LEAP := &"MocapLeapSpin"
const KICK := &"MocapKick"
## STANCE   the ready stance held between blows while the fight lasts: the
##          opening pose of the two-hand combo capture, looped with a slow breath.
const STANCE := &"MocapCombatStance"
## MOVES    sword-stance steps used while fighting with an enemy close: forward,
##          back and sideways, played against the Cossack's facing. Each is
##          optional: a missing file leaves that direction on the plain stance.
const MOVES := {
	&"forward": {"clip": &"MocapStanceForward", "file": "combat_walk_forward.tres", "speed": 1.1},
	&"back": {"clip": &"MocapStanceBack", "file": "combat_walk_back.tres", "speed": 1.0},
	&"left": {"clip": &"MocapStanceLeft", "file": "combat_strafe_left.tres", "speed": 1.14},
	&"right": {"clip": &"MocapStanceRight", "file": "combat_strafe_right.tres", "speed": 1.26},
}
## "speed" is the ground speed (m/s) each clip covers at normal playback,
## measured from its hip travel; the clips play faster or slower to match the
## body.
## GUARD    the block: the sabre raised across the body, in both hands' reach.
const GUARD := &"MocapGuard"
const LIGHT: Array[StringName] = [SLASH, OUTWARD]
const FINISHERS: Array[StringName] = [SPIN, WHIRL, LEAP]

const _CLIP_DIR := "res://assets/animations/cossack_sword/"
static var _loaded_moves: Dictionary = {}
const _STANCE_SOURCE := "two_hand_sword_combo.tres"
## Length of one stance loop (s) and how far the hips sink on the breath (cm).
const _STANCE_LENGTH := 2.4
const _STANCE_BREATH := 0.6
const _SOURCES := {
	SLASH: "sword_and_shield_slash.tres",
	OUTWARD: "stable_sword_outward_slash.tres",
	SPIN: "great_sword_high_spin_attack.tres",
	WHIRL: "sword_and_shield_attack.tres",
	LEAP: "great_sword_jump_attack.tres",
	KICK: "sword_and_shield_kick.tres",
	GUARD: "great_sword_blocking_2.tres",
}

## Same keys as SabreAttacks.DATA (clip seconds, measured from the hand and
## foot speed in each capture), plus:
## chain_start  where a chained press enters the clip, skipping its wind-up
## knockback    how hard the blow shoves the target (m/s); 0 for none
## stagger      how long the shove staggers the target (s)
const DATA := {
	SLASH: {
		"raised": 0.45, "hit_start": 0.48, "hit_end": 0.68, "settled": 0.95, "end": 1.5,
		"damage": 1.0, "reach": 2.5, "arc": 70.0,
		"lunge_start": 0.3, "lunge_end": 0.62, "lunge_speed": 1.6,
		"dust_at": 0.62, "trail_start": 0.44, "trail_end": 0.72, "chain_start": 0.2,
	},
	OUTWARD: {
		"raised": 0.7, "hit_start": 0.74, "hit_end": 0.98, "settled": 1.25, "end": 2.03,
		"damage": 1.2, "reach": 2.6, "arc": 90.0,
		"lunge_start": 0.55, "lunge_end": 0.85, "lunge_speed": 1.0,
		"dust_at": 0.88, "trail_start": 0.7, "trail_end": 1.0, "chain_start": 0.4,
	},
	SPIN: {
		"raised": 0.38, "hit_start": 0.42, "hit_end": 1.22, "settled": 1.45, "end": 1.87,
		"damage": 0.9, "reach": 2.7, "arc": 180.0,
		"lunge_start": 0.05, "lunge_end": 1.5, "lunge_speed": 1.5,
		"dust_at": 1.1, "trail_start": 0.38, "trail_end": 1.25, "chain_start": 0.08,
	},
	WHIRL: {
		"raised": 0.24, "hit_start": 0.27, "hit_end": 0.7, "settled": 0.95, "end": 1.3,
		"damage": 0.9, "reach": 2.6, "arc": 180.0,
		"lunge_start": 0.05, "lunge_end": 1.0, "lunge_speed": 2.2,
		"dust_at": 0.62, "trail_start": 0.25, "trail_end": 0.72, "chain_start": 0.05,
	},
	LEAP: {
		"raised": 0.35, "hit_start": 0.38, "hit_end": 1.55, "settled": 1.75, "end": 2.17,
		"damage": 1.3, "reach": 2.8, "arc": 180.0,
		"lunge_start": 0.05, "lunge_end": 1.9, "lunge_speed": 1.6,
		"dust_at": 1.5, "trail_start": 0.36, "trail_end": 1.56, "chain_start": 0.05,
	},
	KICK: {
		"raised": 0.25, "hit_start": 0.28, "hit_end": 0.46, "settled": 0.75, "end": 1.2,
		"damage": 0.35, "reach": 2.0, "arc": 55.0,
		"lunge_start": 0.15, "lunge_end": 0.38, "lunge_speed": 1.8,
		"dust_at": 0.4, "chain_start": 0.0,
		"knockback": 9.0, "stagger": 0.7,
	},
}


static func has(clip: StringName) -> bool:
	return DATA.has(clip)


## A random clip from pool, other than avoid when the pool allows it.
static func pick(pool: Array[StringName], avoid: StringName = &"") -> StringName:
	var choices := pool.filter(func(clip: StringName) -> bool: return clip != avoid)
	if choices.is_empty():
		choices = pool
	return choices.pick_random()


## Blow data for any player clip: the captures here, else the hand-keyed blows.
static func data(clip: StringName) -> Dictionary:
	return DATA[clip] if DATA.has(clip) else SabreAttacks.data(clip)


## Adds the captured clips to the player's default animation library.
static func install(player: AnimationPlayer) -> bool:
	var library := player.get_animation_library(&"")
	if library == null:
		push_error("MocapAttacks: AnimationPlayer has no default library")
		return false
	for clip in _SOURCES:
		if library.has_animation(clip):
			continue
		var path: String = _CLIP_DIR + _SOURCES[clip]
		var anim := load(path) as Animation
		if anim == null:
			push_error("MocapAttacks: missing clip %s" % path)
			return false
		anim = anim.duplicate(true)
		anim.loop_mode = Animation.LOOP_NONE
		library.add_animation(clip, anim)
	return _install_stance(library) and _install_moves(library)


## Adds whichever step clips exist; absent files are skipped, not errors.
static func _install_moves(library: AnimationLibrary) -> bool:
	for direction in MOVES:
		var clip: StringName = MOVES[direction]["clip"]
		if not library.has_animation(clip):
			var path: String = _CLIP_DIR + MOVES[direction]["file"]
			if not ResourceLoader.exists(path):
				continue
			var anim := (load(path) as Animation).duplicate(true) as Animation
			anim.loop_mode = Animation.LOOP_LINEAR
			library.add_animation(clip, anim)
		_loaded_moves[direction] = clip
	return true


## True when at least one step clip is installed on the player.
static func has_moves() -> bool:
	return not _loaded_moves.is_empty()


## Ground speed of a direction's clip (m/s).
static func move_ground_speed(direction: StringName) -> float:
	return float(MOVES[direction]["speed"]) if MOVES.has(direction) else 1.0


## The step clip for a direction, or fallback when that one is not installed.
static func move_clip(direction: StringName, fallback: StringName) -> StringName:
	if _loaded_moves.has(direction):
		return _loaded_moves[direction]
	return fallback


## Builds the looping stance: every track of the combo capture held at its
## first frame, the hips sinking once per loop to breathe.
static func _install_stance(library: AnimationLibrary) -> bool:
	if library.has_animation(STANCE):
		return true
	var path: String = _CLIP_DIR + _STANCE_SOURCE
	var source := load(path) as Animation
	if source == null:
		push_error("MocapAttacks: missing clip %s" % path)
		return false
	var stance := Animation.new()
	stance.length = _STANCE_LENGTH
	stance.loop_mode = Animation.LOOP_LINEAR
	for track in source.get_track_count():
		var type := source.track_get_type(track)
		if type != Animation.TYPE_POSITION_3D and type != Animation.TYPE_ROTATION_3D:
			continue
		var node_path := source.track_get_path(track)
		var index := stance.add_track(type)
		stance.track_set_path(index, node_path)
		var breathes := type == Animation.TYPE_POSITION_3D and String(node_path).ends_with(":Hips")
		for time in [0.0, _STANCE_LENGTH * 0.5, _STANCE_LENGTH]:
			if type == Animation.TYPE_POSITION_3D:
				var offset := Vector3.DOWN * _STANCE_BREATH if breathes and is_equal_approx(time, _STANCE_LENGTH * 0.5) else Vector3.ZERO
				stance.position_track_insert_key(index, time, source.position_track_interpolate(track, 0.0) + offset)
			else:
				stance.rotation_track_insert_key(index, time, source.rotation_track_interpolate(track, 0.0))
		stance.track_set_interpolation_type(index, Animation.INTERPOLATION_CUBIC if breathes else Animation.INTERPOLATION_LINEAR)
	library.add_animation(STANCE, stance)
	return true
