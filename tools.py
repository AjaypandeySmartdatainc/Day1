# Dummy doctor availability data

doctors = {
    "Dr. Sharma": {
        "specialization": "Cardiologist",
        "available_slots": ["10:00 AM", "12:00 PM", "04:00 PM"]
    },
    "Dr. Verma": {
        "specialization": "Dermatologist",
        "available_slots": ["09:00 AM", "11:00 AM", "03:00 PM"]
    }
}


def check_doctor_availability(doctor_name: str):
    """
    Check available appointment slots for a doctor.
    """

    doctor = doctors.get(doctor_name)

    if not doctor:
        return {
            "success": False,
            "message": "Doctor not found."
        }

    return {
        "success": True,
        "doctor": doctor_name,
        "specialization": doctor["specialization"],
        "available_slots": doctor["available_slots"]
    }